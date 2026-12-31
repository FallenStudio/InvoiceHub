<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, provide, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { VIEW_ACTIVE } from "../modules";
import CompanyPanel from "../components/CompanyPanel.vue";
import CompanyProjects from "../components/CompanyProjects.vue";
import CompanySameNumber from "../components/CompanySameNumber.vue";
import DirectoryPanel from "../components/DirectoryPanel.vue";
import HomeTaskBoard from "../components/HomeTaskBoard.vue";
import InvoiceTagsEditor from "../components/InvoiceTagsEditor.vue";
import ServerDirectoryPanel from "../components/ServerDirectoryPanel.vue";
import TaxFilingCalendarCard from "../components/TaxFilingCalendarCard.vue";
import WorkspaceIcon from "../components/WorkspaceIcon.vue";
import {
  DEFAULT_TASK_RATIO,
  HOME_LAYOUT_OPTIONS,
  type HomeLayoutMode,
  computeSplitWidths,
  isSplitLayout,
  loadHomeLayoutPrefs,
  ratioAfterPhysicalDelta,
  saveHomeLayoutPrefs,
} from "../homeLayout";
import type { HomeTaskItem, HomeTaskScope } from "../homeTasksMarkdown";
import { RELATIONS, SAME_NUMBER } from "../relations";
import { showUndoSnackbar } from "../snackbar";
import { useCompaniesStore } from "../stores/companies";
import { useHomeTasksStore } from "../stores/homeTasks";
import { useSourcesStore } from "../stores/sources";
import { useSystemStore } from "../stores/system";
import type { TaxKbCalendarItem } from "../stores/taxKb";
import { type WorkspaceTab, useWorkspaceStore } from "../stores/workspace";
import { toast } from "../toast";
import { vTooltip } from "../tooltip";

// Workspace home (WS-01): sidebar + tabs. Every open tab stays mounted (v-show) so its
// filters, results and scroll survive switching; closing or clearing tabs reveals the
// multi-layout Start workbench (Notion-style Markdown tasks + 12366 filing calendar).
const companies = useCompaniesStore();
const sources = useSourcesStore();
const homeTasks = useHomeTasksStore();
const route = useRoute();
const router = useRouter();
const props = withDefaults(defineProps<{ active?: boolean; sidebarOpen?: boolean }>(), { active: true, sidebarOpen: false });
const emit = defineEmits<{ toggleSidebar: []; openServerPanel: [sourceId: string] }>();
provide(VIEW_ACTIVE, computed(() => props.active));
const system = useSystemStore();
const workspace = useWorkspaceStore();

// ---- Home Start workbench multi-layout & resizable splitter state ----
const layoutPrefs = ref(loadHomeLayoutPrefs());
const layoutMenuOpen = ref(false);
const layoutAnchorRef = ref<HTMLButtonElement | null>(null);
const layoutMenuRef = ref<HTMLElement | null>(null);
const workbenchRef = ref<HTMLElement | null>(null);
const wsContentRef = ref<HTMLElement | null>(null);
const workbenchWidth = ref(0);

// Independent per-tab scroll positions inside the shared .ws-content container.
// Without explicit save/restore, switching tabs inherits the previous tab's scrollTop.
const tabScrollPositions = new Map<string, { top: number; left: number }>();
const activeScrollKey = computed(() => {
  const group = workspace.globalOpen ? "__global__" : (companies.selectedId ?? "__global__");
  const target = workspace.tabs.length ? (workspace.activeId ?? "__none__") : "__start__";
  return `${group}::${target}`;
});
const activeTabRefresh = computed(() => workspace.active?.refresh ?? 0);

function captureTabScroll(key: string): void {
  const el = wsContentRef.value;
  if (!el || !key) return;
  tabScrollPositions.set(key, { top: el.scrollTop, left: el.scrollLeft });
}

function restoreTabScroll(key: string): void {
  const el = wsContentRef.value;
  if (!el) return;
  const saved = tabScrollPositions.get(key) ?? { top: 0, left: 0 };
  el.scrollTop = saved.top;
  el.scrollLeft = saved.left;
}

function onWsContentScroll(): void {
  captureTabScroll(activeScrollKey.value);
}

watch(
  activeScrollKey,
  (nextKey, prevKey) => {
    if (prevKey) captureTabScroll(prevKey);
    void nextTick(() => {
      if (activeScrollKey.value !== nextKey) return;
      restoreTabScroll(nextKey);
      if (typeof requestAnimationFrame === "function") {
        requestAnimationFrame(() => {
          if (activeScrollKey.value === nextKey) restoreTabScroll(nextKey);
        });
      }
    });
  },
  { flush: "sync" },
);

watch(activeTabRefresh, (nextVal, prevVal) => {
  if (prevVal === undefined || nextVal === prevVal) return;
  const key = activeScrollKey.value;
  tabScrollPositions.set(key, { top: 0, left: 0 });
  void nextTick(() => restoreTabScroll(key));
});

watch(
  () => workspace.allTabs.map((item) => item.id).join("\u001f"),
  () => {
    const liveIds = new Set(workspace.allTabs.map((item) => item.id));
    for (const key of Array.from(tabScrollPositions.keys())) {
      const tabPart = key.split("::").slice(1).join("::");
      if (tabPart !== "__start__" && tabPart !== "__none__" && !liveIds.has(tabPart)) {
        tabScrollPositions.delete(key);
      }
    }
  },
);
const isDragging = ref(false);
let dragStartX = 0;
let dragStartTaskPx = 0;
let dragPreRatio = DEFAULT_TASK_RATIO;
let dragRafId: number | null = null;
let dragPendingRatio: number | null = null;
let dragPointerId: number | null = null;
let dragHandleEl: HTMLElement | null = null;
let resizeObserver: ResizeObserver | null = null;

const currentLayoutOption = computed(
  () => HOME_LAYOUT_OPTIONS.find((item) => item.id === layoutPrefs.value.layout) ?? HOME_LAYOUT_OPTIONS[0]!,
);
const splitMetrics = computed(() =>
  computeSplitWidths(workbenchWidth.value, layoutPrefs.value.taskRatio),
);
const splitActive = computed(
  () => isSplitLayout(layoutPrefs.value.layout) && splitMetrics.value.canSplit,
);
const canResetRatio = computed(
  () =>
    isSplitLayout(layoutPrefs.value.layout) &&
    Math.abs(layoutPrefs.value.taskRatio - DEFAULT_TASK_RATIO) >= 0.005,
);
const workbenchStyle = computed<Record<string, string> | undefined>(() => {
  if (!splitActive.value) return undefined;
  const { taskPx, calPx } = splitMetrics.value;
  return layoutPrefs.value.layout === "tasks-left"
    ? { gridTemplateColumns: `${taskPx}px 12px ${calPx}px` }
    : { gridTemplateColumns: `${calPx}px 12px ${taskPx}px` };
});
const splitterAriaValueText = computed(
  () => `待办 ${splitMetrics.value.taskPercent}% · 日历 ${splitMetrics.value.calPercent}%`,
);

function persistLayoutPrefs(): void {
  saveHomeLayoutPrefs(layoutPrefs.value);
}

function setHomeLayout(mode: HomeLayoutMode): void {
  layoutPrefs.value.layout = mode;
  persistLayoutPrefs();
  layoutMenuOpen.value = false;
  layoutAnchorRef.value?.focus();
}

function setEmbeddedExpanded(expanded: boolean): void {
  layoutPrefs.value.embeddedExpanded = expanded;
  persistLayoutPrefs();
}

function resetSplitRatio(): void {
  layoutPrefs.value.taskRatio = DEFAULT_TASK_RATIO;
  persistLayoutPrefs();
  layoutMenuOpen.value = false;
}

function closeLayoutMenu(restoreFocus = false): void {
  if (!layoutMenuOpen.value) return;
  layoutMenuOpen.value = false;
  if (restoreFocus) layoutAnchorRef.value?.focus();
}

async function toggleLayoutMenu(): Promise<void> {
  layoutMenuOpen.value = !layoutMenuOpen.value;
  if (!layoutMenuOpen.value) return;
  await nextTick();
  const checked = layoutMenuRef.value?.querySelector<HTMLButtonElement>('[aria-checked="true"]');
  (checked ?? layoutMenuRef.value?.querySelector<HTMLButtonElement>('[role="menuitemradio"]'))?.focus();
}

function onLayoutMenuKeydown(event: KeyboardEvent): void {
  if (event.key === "Escape") {
    event.preventDefault();
    closeLayoutMenu(true);
    return;
  }
  if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
  event.preventDefault();
  const items = Array.from(
    layoutMenuRef.value?.querySelectorAll<HTMLButtonElement>('[role="menuitemradio"], [role="menuitem"]') ?? [],
  ).filter((el) => !el.disabled);
  if (!items.length) return;
  const idx = items.indexOf(document.activeElement as HTMLButtonElement);
  const next = event.key === "ArrowDown"
    ? (idx + 1 + items.length) % items.length
    : (idx - 1 + items.length) % items.length;
  items[next]?.focus();
}

function onDocumentPointerDown(event: MouseEvent): void {
  if (!layoutMenuOpen.value) return;
  const target = event.target as Node | null;
  if (!target) return;
  if (layoutAnchorRef.value?.contains(target) || layoutMenuRef.value?.contains(target)) return;
  closeLayoutMenu(false);
}

function measureWorkbench(): void {
  const el = workbenchRef.value;
  if (!el) return;
  const next = Math.round(el.getBoundingClientRect().width);
  if (next > 0 && next !== workbenchWidth.value) {
    workbenchWidth.value = next;
  }
}

function cleanupDrag(commit: boolean): void {
  if (dragRafId !== null) {
    cancelAnimationFrame(dragRafId);
    dragRafId = null;
  }
  if (commit && dragPendingRatio !== null) {
    layoutPrefs.value.taskRatio = dragPendingRatio;
  }
  dragPendingRatio = null;
  if (dragHandleEl) {
    if (dragPointerId !== null && typeof dragHandleEl.releasePointerCapture === "function") {
      try {
        if (dragHandleEl.hasPointerCapture?.(dragPointerId)) {
          dragHandleEl.releasePointerCapture(dragPointerId);
        }
      } catch {
        // Ignore if capture was already released by browser.
      }
    }
    dragHandleEl.removeEventListener("pointermove", onSplitterMove);
    dragHandleEl.removeEventListener("pointerup", onSplitterUp);
    dragHandleEl.removeEventListener("pointercancel", onSplitterCancel);
    dragHandleEl.removeEventListener("lostpointercapture", onSplitterLostCapture);
  }
  window.removeEventListener("keydown", onDragKeydown, true);
  dragHandleEl = null;
  dragPointerId = null;
  if (isDragging.value) {
    isDragging.value = false;
    document.body.classList.remove("is-home-resizing");
    if (commit) persistLayoutPrefs();
  }
}

function onDragKeydown(event: KeyboardEvent): void {
  if (event.key !== "Escape" || !isDragging.value) return;
  event.preventDefault();
  event.stopPropagation();
  layoutPrefs.value.taskRatio = dragPreRatio;
  cleanupDrag(false);
}

function onSplitterMove(event: PointerEvent): void {
  if (!isDragging.value || !isSplitLayout(layoutPrefs.value.layout)) return;
  const nextRatio = ratioAfterPhysicalDelta(
    layoutPrefs.value.layout,
    workbenchWidth.value,
    dragStartTaskPx,
    event.clientX - dragStartX,
  );
  dragPendingRatio = nextRatio;
  if (dragRafId === null) {
    dragRafId = requestAnimationFrame(() => {
      dragRafId = null;
      if (dragPendingRatio !== null) {
        layoutPrefs.value.taskRatio = dragPendingRatio;
      }
    });
  }
}

function onSplitterUp(): void {
  cleanupDrag(true);
}

function onSplitterCancel(): void {
  layoutPrefs.value.taskRatio = dragPreRatio;
  cleanupDrag(false);
}

function onSplitterLostCapture(): void {
  if (isDragging.value) cleanupDrag(true);
}

function startSplitterDrag(event: PointerEvent): void {
  if (event.button !== 0 || !splitActive.value) return;
  event.preventDefault();
  const handle = event.currentTarget as HTMLElement;
  measureWorkbench();
  dragStartX = event.clientX;
  dragStartTaskPx = splitMetrics.value.taskPx;
  dragPreRatio = layoutPrefs.value.taskRatio;
  dragHandleEl = handle;
  dragPointerId = event.pointerId;
  isDragging.value = true;
  document.body.classList.add("is-home-resizing");
  // Dismiss any open hover tooltip or floating calendar popup before dragging.
  window.dispatchEvent(new Event("scroll"));
  try {
    handle.setPointerCapture?.(event.pointerId);
  } catch {
    // Non-fatal in synthetic environments without active pointer capture.
  }
  handle.addEventListener("pointermove", onSplitterMove);
  handle.addEventListener("pointerup", onSplitterUp);
  handle.addEventListener("pointercancel", onSplitterCancel);
  handle.addEventListener("lostpointercapture", onSplitterLostCapture);
  window.addEventListener("keydown", onDragKeydown, true);
}

function onSplitterKeydown(event: KeyboardEvent): void {
  if (!splitActive.value || !isSplitLayout(layoutPrefs.value.layout)) return;
  if (event.key === "Home") {
    event.preventDefault();
    resetSplitRatio();
    return;
  }
  if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
  event.preventDefault();
  const stepPx = event.shiftKey ? 4 : 16;
  const physicalDelta = event.key === "ArrowRight" ? stepPx : -stepPx;
  layoutPrefs.value.taskRatio = ratioAfterPhysicalDelta(
    layoutPrefs.value.layout,
    workbenchWidth.value,
    splitMetrics.value.taskPx,
    physicalDelta,
  );
  persistLayoutPrefs();
}

const companyOf = (tab: WorkspaceTab) => companies.companies.find((item) => item.id === tab.companyId) ?? null;
const otherCompanyOf = (tab: WorkspaceTab) => companies.companies.find((item) => item.id === tab.otherCompanyId) ?? null;
const dirLabel = (company: { subdirs: { key: string; label: string }[] }, key?: string) => company.subdirs.find((item) => item.key === key)?.label ?? key ?? "";

function title(tab: WorkspaceTab): string {
  if (tab.kind === "server-dir") {
    const srcName = sources.byId(tab.sourceId ?? "")?.name || tab.sourceLabel || "服务器";
    const sub = tab.dirLabel && tab.dirLabel !== srcName ? ` · ${tab.dirLabel}` : "";
    return `${srcName}${sub}`;
  }
  const company = companyOf(tab);
  if (tab.kind === "new-company") return "添加公司资料夹";
  if (tab.kind === "tags") return "发票标签";
  if (!company) return "（已删除）";
  if (tab.kind === "directory") return `${company.name} · ${company.subdirs.find((item) => item.key === tab.dirKey)?.label ?? tab.dirKey}`;
  if (tab.kind === "project") return `${company.name} · ${tab.project}`;
  if (tab.kind === "compare" && tab.relation === SAME_NUMBER) {
    const other = otherCompanyOf(tab);
    if (!other) return "（已删除）";
    const right = other.id === company.id ? dirLabel(other, tab.otherDirKey) : `${other.name} · ${dirLabel(other, tab.otherDirKey)}`;
    return `${company.name} · ${dirLabel(company, tab.dirKey)} ⇄ ${right}`;
  }
  if (tab.kind === "compare") {
    const relation = RELATIONS.find((item) => item.id === tab.relation);
    return `${company.name} · ${relation ? relation.label.split("（")[0] : "勾稽"}`;
  }
  return company.name;
}

// Stable DOM ids per tab (indexes shift when a tab closes).
const domId = (tab: WorkspaceTab) => tab.id.replace(/[^A-Za-z0-9_-]/g, (char) => `_${char.codePointAt(0)!.toString(36)}`);

const ICONS: Record<WorkspaceTab["kind"], string> = { company: "building", directory: "folder", project: "project", compare: "compare", "new-company": "plus", tags: "pick", "server-dir": "server" };

function activate(tab: WorkspaceTab) {
  workspace.activeId = tab.id;
  if (tab.companyId) {
    const path = tab.kind === "company" ? "/" : tab.kind === "compare" ? "/review?view=same_number" : "/data";
    void router.push(path);
  }
}

function clearAllTabs(): void {
  const snapshot = workspace.clearTabs();
  const clearedCount = snapshot.entries.reduce((sum, entry) => sum + entry.tabs.length, 0);
  if (!clearedCount) return;
  showUndoSnackbar(`已清空 ${clearedCount} 个标签页，回到首页`, () => {
    workspace.restoreTabs(snapshot);
  });
}

function onTabKey(event: KeyboardEvent, index: number): void {
  const tabs = workspace.tabs;
  let next = -1;
  if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
  else if (event.key === "ArrowLeft") next = (index - 1 + tabs.length) % tabs.length;
  else if (event.key === "Delete") {
    workspace.close(tabs[index]!.id);
    return;
  } else return;
  event.preventDefault();
  activate(tabs[next]!);
  document.getElementById(`ws-tab-${domId(tabs[next]!)}`)?.focus();
}

// A tab whose company or server source was deleted closes itself instead of showing stale data.
watch(
  () => companies.list,
  (list) => {
    if (!list) return;
    for (const id of Object.keys(workspace.groups)) {
      if (id !== "__global__" && !list.companies.some(item => item.id === id)) workspace.closeCompany(id);
    }
    for (const tab of workspace.allTabs) {
      if (tab.otherCompanyId && !otherCompanyOf(tab)) workspace.closeCompany(tab.otherCompanyId);
      for (const [id, key] of [[tab.companyId, tab.dirKey], [tab.otherCompanyId, tab.otherDirKey]]) {
        const company = list.companies.find(item => item.id === id);
        if (company && key && !company.subdirs.some(item => item.key === key && (!item.hidden || company.bound_source_roles?.includes(key)))) {
          workspace.closeDirectory(company.id, key);
        }
      }
    }
  },
  { immediate: true },
);

watch(
  () => sources.sources,
  (list) => {
    if (!list.length && sources.loading) return;
    for (const tab of workspace.allTabs) {
      if (tab.kind === "server-dir" && tab.sourceId && !sources.byId(tab.sourceId) && !sources.loading) {
        workspace.close(tab.id);
      }
    }
  },
);

const backgroundLabels: Record<string, string> = {
  initializing: "后台同步准备中",
  running: "正在后台同步",
  ready: "后台同步就绪",
  failed: "后台同步失败",
};
const isFirstLaunch = computed(() => companies.list !== null && companies.companies.length === 0);
const showingStart = computed(() => props.active && workspace.tabs.length === 0);

watch(
  showingStart,
  (visible) => {
    if (visible) {
      void homeTasks.load(true);
      void nextTick(measureWorkbench);
    } else {
      closeLayoutMenu(false);
      cleanupDrag(false);
    }
  },
  { immediate: true },
);

watch(workbenchRef, (el) => {
  resizeObserver?.disconnect();
  resizeObserver = null;
  if (!el) return;
  measureWorkbench();
  if (typeof ResizeObserver === "function") {
    resizeObserver = new ResizeObserver(() => measureWorkbench());
    resizeObserver.observe(el);
  }
});

function openCompanyTax(): void {
  // 日历地区与税费入口跟随侧栏选中的公司。监控目录所属公司可能不同，不能借跳转换公司。
  if (!companies.selected) return;
  const query: Record<string, string> = { workflow: "tax" };
  if (typeof route.query.no_skin === "string" && route.query.no_skin) {
    query.no_skin = route.query.no_skin;
  }
  void router.push({ name: "bookkeeping", query });
}

async function onAddDeadlineTask(payload: { date: string; item: TaxKbCalendarItem }): Promise<void> {
  try {
    const res = await homeTasks.addFromTaxDeadline(payload.date, payload.item.tax_item, payload.item.calendar_id);
    toast(res.duplicate ? "该征期事项已在当日待办清单中" : `已将「${payload.item.tax_item}」加入 ${payload.date} 待办`);
  } catch {
    // Error surfaced inside HomeTaskBoard.
  }
}

async function onToggleActivityTask(task: HomeTaskItem): Promise<void> {
  try {
    await homeTasks.toggleTask(task);
  } catch {
    // Error surfaced inside HomeTaskBoard.
  }
}

function onFocusTaskScope(payload: { scope: HomeTaskScope; date: string }): void {
  homeTasks.focusScopeDate(payload.scope, payload.date);
}

function onNeedMonthSummary(monthStr: string): void {
  void homeTasks.ensureMonthSummary(monthStr);
}

function onHomeStartRefresh(): void {
  void homeTasks.load();
}

onMounted(() => {
  if (!companies.list) void companies.load();
  window.addEventListener("workspace:home-start-refresh", onHomeStartRefresh);
  window.addEventListener("mousedown", onDocumentPointerDown);
  window.addEventListener("resize", measureWorkbench);
  void nextTick(measureWorkbench);
});

onBeforeUnmount(() => {
  cleanupDrag(false);
  resizeObserver?.disconnect();
  resizeObserver = null;
  window.removeEventListener("workspace:home-start-refresh", onHomeStartRefresh);
  window.removeEventListener("mousedown", onDocumentPointerDown);
  window.removeEventListener("resize", measureWorkbench);
});
</script>

<template>
  <div class="ws-home">
    <div class="ws-main">
      <div class="ws-tabbar" :class="{ 'ws-tabbar--empty': !workspace.tabs.length }">
        <button type="button" class="ws-sidebar-toggle" v-tooltip="'展开/收起公司与目录侧栏'" :aria-expanded="sidebarOpen" @click="$emit('toggleSidebar')"><WorkspaceIcon name="building" />公司与目录</button>
        <div class="ws-tabs" role="tablist" aria-label="已打开">
          <div
            v-for="(tab, index) in workspace.tabs"
            :key="tab.id"
            class="ws-tab"
            :class="{ 'ws-tab--active': tab.id === workspace.activeId }"
            @auxclick.middle="workspace.close(tab.id)"
          >
            <button
              :id="`ws-tab-${domId(tab)}`"
              type="button"
              role="tab"
              :aria-selected="tab.id === workspace.activeId"
              :aria-controls="`ws-panel-${domId(tab)}`"
              :tabindex="tab.id === workspace.activeId ? 0 : -1"
              v-tooltip="title(tab)"
              @click="activate(tab)"
              @keydown="onTabKey($event, index)"
            >
              <WorkspaceIcon :name="ICONS[tab.kind]" />
              <span class="ws-tab__title">{{ title(tab) }}</span>
            </button>
            <button type="button" class="ws-tab__close" v-tooltip="`关闭 ${title(tab)}`" :aria-label="`关闭 ${title(tab)}`" @click="workspace.close(tab.id)"><WorkspaceIcon name="x" /></button>
          </div>
        </div>
        <button
          v-if="workspace.tabs.length"
          type="button"
          class="ws-tabs-clear"
          v-tooltip="'清空全部标签页，回到首页日历与待办'"
          aria-label="清空标签页"
          @click="clearAllTabs"
        ><WorkspaceIcon name="x" /><span>清空标签</span></button>
        <div v-else class="home-layout-picker">
          <button
            ref="layoutAnchorRef"
            type="button"
            class="home-layout-trigger"
            data-guide-anchor="home-layout-trigger"
            aria-haspopup="menu"
            :aria-expanded="layoutMenuOpen"
            :aria-label="`首页布局：${currentLayoutOption.label}`"
            v-tooltip="'切换首页工作台布局与分栏比例'"
            @click="toggleLayoutMenu"
          >
            <svg class="home-layout-svg" viewBox="0 0 18 18" aria-hidden="true">
              <rect x="2" y="3" width="14" height="12" rx="2" />
              <path v-if="layoutPrefs.layout === 'tasks-left'" d="M10.5 3v12" />
              <path v-else-if="layoutPrefs.layout === 'calendar-left'" d="M7.5 3v12" />
              <path v-else-if="layoutPrefs.layout === 'stacked'" d="M2 8.5h14" />
              <path v-else d="M4.5 6.5h9M4.5 10h9M4.5 12.5h6" />
            </svg>
            <span>布局 · {{ currentLayoutOption.label }}</span>
            <WorkspaceIcon name="chev" class="home-layout-trigger__chev" />
          </button>

          <div
            v-if="layoutMenuOpen"
            ref="layoutMenuRef"
            class="home-layout-menu"
            role="menu"
            aria-label="首页工作台布局"
            @keydown="onLayoutMenuKeydown"
          >
            <button
              v-for="opt in HOME_LAYOUT_OPTIONS"
              :key="opt.id"
              type="button"
              role="menuitemradio"
              class="home-layout-menu__item"
              :aria-checked="layoutPrefs.layout === opt.id"
              @click="setHomeLayout(opt.id)"
            >
              <svg class="home-layout-svg" viewBox="0 0 18 18" aria-hidden="true">
                <rect x="2" y="3" width="14" height="12" rx="2" />
                <path v-if="opt.id === 'tasks-left'" d="M10.5 3v12" />
                <path v-else-if="opt.id === 'calendar-left'" d="M7.5 3v12" />
                <path v-else-if="opt.id === 'stacked'" d="M2 8.5h14" />
                <path v-else d="M4.5 6.5h9M4.5 10h9M4.5 12.5h6" />
              </svg>
              <span class="home-layout-menu__text">
                <strong>{{ opt.label }}</strong>
                <small>{{ opt.hint }}</small>
              </span>
              <span class="home-layout-menu__check" aria-hidden="true">{{ layoutPrefs.layout === opt.id ? "✓" : "" }}</span>
            </button>

            <div v-if="isSplitLayout(layoutPrefs.layout)" class="home-layout-menu__sep" role="separator" />
            <button
              v-if="isSplitLayout(layoutPrefs.layout)"
              type="button"
              role="menuitem"
              class="home-layout-menu__reset"
              :disabled="!canResetRatio"
              @click="resetSplitRatio"
            >恢复默认比例（58% / 42%）</button>
          </div>
        </div>
      </div>

      <div ref="wsContentRef" class="ws-content" @scroll.passive="onWsContentScroll">
        <template v-for="tab in workspace.allTabs" :key="`${tab.id}#${tab.refresh}`">
          <div v-show="tab.id === workspace.activeId && workspace.tabs.includes(tab)" :id="`ws-panel-${domId(tab)}`" role="tabpanel" :aria-labelledby="`ws-tab-${domId(tab)}`">
            <InvoiceTagsEditor v-if="tab.kind === 'tags'" />
            <ServerDirectoryPanel
              v-else-if="tab.kind === 'server-dir' && tab.sourceId"
              :source-id="tab.sourceId"
              :parent-id="tab.parentId ?? ''"
              :active="props.active && tab.id === workspace.activeId"
              @open-panel="emit('openServerPanel', $event)"
            />
            <template v-else-if="companyOf(tab)">
              <CompanyPanel v-if="tab.kind === 'company'" :company="companyOf(tab)!" :active="props.active && tab.id === workspace.activeId" />
              <DirectoryPanel v-else-if="tab.kind === 'directory'" :company="companyOf(tab)!" :dir-key="tab.dirKey!" />
              <section v-else-if="tab.kind === 'project'" :aria-label="title(tab)">
                <header class="detail-header"><h2>{{ title(tab) }}</h2><p class="muted">项目取自发票备注的“项目名称”，没有的可在下方人工指定。</p></header>
                <CompanyProjects :company="companyOf(tab)!" :focus="tab.project" />
              </section>
              <section v-else-if="tab.kind === 'compare' && tab.relation === SAME_NUMBER" :aria-label="title(tab)">
                <header class="detail-header"><h2>⇄ 同号检查：{{ title(tab) }}</h2><p class="muted">核对这两个目录里有没有相同或重复的发票号码；只读，不会修改任何文件。</p></header>
                <CompanySameNumber v-if="otherCompanyOf(tab)" :company="companyOf(tab)!" :dir-key="tab.dirKey!" :other-company="otherCompanyOf(tab)!" :other-dir-key="tab.otherDirKey!" :active="props.active && tab.id === workspace.activeId" />
                <p v-else class="muted">另一家公司已删除。</p>
              </section>
            </template>
          </div>
        </template>

        <section
          v-if="!workspace.tabs.length"
          class="ws-start"
          :class="`ws-start--${layoutPrefs.layout}`"
          aria-label="起始页"
        >
          <div
            ref="workbenchRef"
            class="home-workbench"
            :class="[
              `home-workbench--${layoutPrefs.layout}`,
              {
                'is-split-active': splitActive,
                'is-dragging': isDragging,
                'is-cal-narrow': splitActive && splitMetrics.calPx <= 390,
              },
            ]"
            :style="workbenchStyle"
          >
            <HomeTaskBoard class="home-workbench__tasks" data-guide-anchor="home-task-board" />

            <div
              v-if="splitActive"
              class="home-splitter"
              :class="{ 'is-dragging': isDragging }"
              role="separator"
              tabindex="0"
              aria-orientation="vertical"
              aria-label="拖动调整待办与日历占比，双击或按 Home 恢复默认"
              :aria-valuemin="Math.round(splitMetrics.minRatio * 100)"
              :aria-valuemax="Math.round(splitMetrics.maxRatio * 100)"
              :aria-valuenow="splitMetrics.taskPercent"
              :aria-valuetext="splitterAriaValueText"
              v-tooltip="'拖动调整两侧占比 · 双击复位'"
              @pointerdown="startSplitterDrag"
              @dblclick="resetSplitRatio"
              @keydown="onSplitterKeydown"
            >
              <span class="home-splitter__line" aria-hidden="true" />
              <span class="home-splitter__thumb" aria-hidden="true" />
              <span v-if="isDragging" class="home-splitter__pill" role="status" aria-live="polite">
                {{ splitterAriaValueText }}
              </span>
            </div>

            <div class="home-workbench__calendar" data-guide-anchor="home-tax-calendar">
              <TaxFilingCalendarCard
                compact
                show-shortcuts
                interactive-days
                :embedded="layoutPrefs.layout === 'embedded'"
                :embedded-expanded="layoutPrefs.embeddedExpanded"
                :selected-date="homeTasks.selectedDate"
                :today-date="homeTasks.today"
                :now-date="homeTasks.nowDate"
                :task-days="homeTasks.calendarDays"
                :date-activity="homeTasks.dateActivity"
                :default-region-code="companies.selected?.region_code || ''"
                :company-name="companies.selected?.name || null"
                @update:embedded-expanded="setEmbeddedExpanded($event)"
                @select-date="homeTasks.selectDate($event)"
                @month-change="homeTasks.setCalendarMonth($event)"
                @need-month-summary="onNeedMonthSummary"
                @add-deadline-task="onAddDeadlineTask"
                @toggle-activity-task="onToggleActivityTask"
                @focus-task-scope="onFocusTaskScope"
                @open-tax-kb="$router.push({ name: 'tax-kb', query: $route.query })"
                @open-company-tax="openCompanyTax"
                @open-settings="$router.push({ name: 'settings', hash: '#tax-kb', query: $route.query })"
              />
            </div>
          </div>

          <footer v-if="isFirstLaunch || system.health" class="home-start-foot">
            <div v-if="isFirstLaunch" class="home-start-foot__empty">
              <span>尚未登记公司资料夹，可随时开始：</span>
              <button type="button" class="home-text-action" aria-haspopup="dialog" @click="workspace.createOpen = true">添加公司资料夹</button>
              <button type="button" class="home-text-action" @click="$router.push({ name: 'temporary', query: $route.query })">临时识别</button>
              <button type="button" class="home-text-action" @click="emit('openServerPanel', '')">连接服务器目录</button>
            </div>
            <div v-if="system.health" class="home-start-foot__meta">
              <span>v{{ system.health.product_version || "—" }}</span>
              <span v-if="system.health.background_status">{{ backgroundLabels[system.health.background_status] || "后台同步状态未知" }}</span>
              <details v-if="system.health.watch_dir" class="home-start-foot__dir">
                <summary>查看监控目录</summary>
                <span>{{ system.health.watch_dir }}</span>
              </details>
            </div>
          </footer>
        </section>
      </div>
    </div>
  </div>
</template>
