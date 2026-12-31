<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import AppearanceToggle from "./components/AppearanceToggle.vue";
import WorkspaceIcon from "./components/WorkspaceIcon.vue";
import WorkspaceSidebar from "./components/WorkspaceSidebar.vue";
import WorkspaceModule from "./components/WorkspaceModule.vue";
import CompanyBusinessHost from "./components/CompanyBusinessHost.vue";
import HomeView from "./views/HomeView.vue";
import TaxKnowledgeBase from "./components/TaxKnowledgeBase.vue";
import TemporaryRecognitionView from "./views/TemporaryRecognitionView.vue";
import { skinBypassRequested } from "./appearance";
import {
  PILLARS, MODULES, destination,
  workspaceDestination,
  type ModuleId,
} from "./modules";
import { useAgentsStore } from "./stores/agents";
import { useModulesStore } from "./stores/modules";
import { useCompaniesStore } from "./stores/companies";
import { useSystemStore } from "./stores/system";
import { useWorkspaceStore } from "./stores/workspace";
import AgentActivityModal from "./components/AgentActivityModal.vue";
import AgentApprovalModal from "./components/AgentApprovalModal.vue";
import WsModal from "./components/WsModal.vue";
import ShutdownDialog from "./components/ShutdownDialog.vue";
import CompanyCreateForm from "./components/CompanyCreateForm.vue";
import WorkspaceSearchModal from "./components/WorkspaceSearchModal.vue";
import ServerConnectModal from "./components/ServerConnectModal.vue";
import ServerSourcesPanel from "./components/ServerSourcesPanel.vue";
import StickyHorizontalScrollbars from "./components/StickyHorizontalScrollbars.vue";
import FeedbackDialog from "./components/FeedbackDialog.vue";
import HotCoffeeCup from "./components/HotCoffeeCup.vue";
import SponsorModal from "./components/SponsorModal.vue";
import VisualAtlas from "./components/guide/VisualAtlas.vue";
import SpotlightTour from "./components/guide/SpotlightTour.vue";
import { useGuideTour } from "./composables/useGuideTour";
import { resolveGuideModuleId } from "./guides/guideContext";
import { companySourceKey } from "./stores/companies";
import type { FolderRole } from "./api/types";
import { useSourcesStore } from "./stores/sources";
import { useNotificationsStore } from "./stores/notifications";
import { toast, toastMessage } from "./toast";
import { vTooltip } from "./tooltip";
import {
  pauseSnackbarTimer,
  resumeSnackbarTimer,
  showUndoSnackbar,
  snackbarState,
  triggerSnackbarUndo,
} from "./snackbar";

const system = useSystemStore();
const companies = useCompaniesStore();
const workspace = useWorkspaceStore();
const modules = useModulesStore();
const sourcesStore = useSourcesStore();
const notifications = useNotificationsStore();
const agents = useAgentsStore();
const guide = useGuideTour();
const route = useRoute();
const router = useRouter();
const recovery = computed(() => skinBypassRequested(route.query.no_skin));
// Only the workspace rail top-left brand emblem mirrors non-default desktop app icons
// (orange/teal/violet); website default, Home welcome, About, and classic pages stay "hi.".
const railBrandIconUrl = computed(() => {
  const iconId = notifications.selectedIcon;
  if (!iconId || iconId === "website") return "";
  return notifications.selectedIconPreviewUrl;
});
// /temporary stays a real route (desktop drag-in targets it), but like the prototype it is a
// dialog over the view that was open before; closing returns to that view's address.
const underlay = ref<{ name: string; path: string }>({ name: "home", path: "/" });
watch(() => route.fullPath, () => { if (route.name !== "temporary") underlay.value = { name: String(route.name ?? "home"), path: route.fullPath }; }, { immediate: true });
const shown = computed(() => route.name === "temporary" ? underlay.value.name : String(route.name ?? "home"));

const page = computed(() => destination(shown.value, route.name === "temporary"
  ? router.resolve(underlay.value.path).query : route.query));
const globalModule = computed(() => ["settings", "ocr", "tax-kb"].includes(shown.value));
const tabPage = computed(() => ["home", "data", "projects", "same_number"].includes(page.value.view));
const needsChoice = computed(() => !globalModule.value && !companies.selected && !workspace.globalOpen
  && (companies.companies.length > 0 || shown.value !== "home"));
const hosts = ref(new Set<string>());
const toolsOpen = ref(false);
const toolsPos = ref({ top: 0, left: 0 });
const toolsAnchor = ref<HTMLElement | null>(null);
const toolsMenu = ref<HTMLElement | null>(null);
function closeTools() { toolsOpen.value = false; }
async function toggleTools() {
  toolsOpen.value = !toolsOpen.value;
  if (!toolsOpen.value) return;
  await nextTick();
  const anchor = toolsAnchor.value?.getBoundingClientRect();
  const menu = toolsMenu.value;
  if (!anchor || !menu) return;
  toolsPos.value = {
    left: Math.max(8, Math.min(anchor.right + 6, window.innerWidth - menu.offsetWidth - 8)),
    top: Math.max(8, Math.min(window.innerWidth <= 760 ? anchor.bottom + 4 : anchor.top, window.innerHeight - menu.offsetHeight - 8)),
  };
  menu.querySelector<HTMLButtonElement>("button")?.focus();
}

function onToolsKeydown(event: KeyboardEvent): void {
  if (event.key === "Escape") {
    event.preventDefault();
    closeTools();
    toolsAnchor.value?.focus();
    return;
  }
  if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
  event.preventDefault();
  const items = Array.from(toolsMenu.value?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]') ?? []);
  if (!items.length) return;
  const current = items.indexOf(document.activeElement as HTMLButtonElement);
  const next = event.key === "ArrowDown"
    ? (current + 1 + items.length) % items.length
    : (current - 1 + items.length) % items.length;
  items[next]?.focus();
}

function onDocumentPointerDown(event: MouseEvent): void {
  if (!toolsOpen.value) return;
  const target = event.target as Node | null;
  if (!target) return;
  if (toolsAnchor.value?.contains(target) || toolsMenu.value?.contains(target)) return;
  closeTools();
}

function closeTemporary(): void { void router.push(underlay.value.path); }
const classic = computed(() => !tabPage.value);
const moduleDimmed = computed(() => classic.value && modules.modals[shown.value as ModuleId] === true);
const appearance = ref<InstanceType<typeof AppearanceToggle>>();
const eventError = ref(false);
const sidebarOpen = ref(false);
const feedbackOpen = ref(false);
const feedbackVisited = ref(false);
const feedbackKind = ref<"bug" | "feature">("feature");
function openFeedback(nextKind: "bug" | "feature" = "feature"): void {
  feedbackKind.value = nextKind;
  feedbackVisited.value = true;
  feedbackOpen.value = true;
}
function closeFeedback(): void { feedbackOpen.value = false; }
const serverOpen = ref(false);
const serverConnectOpen = ref(false);

async function openServerEntry(): Promise<void> {
  sidebarOpen.value = false;
  const list = sourcesStore.sources.length ? sourcesStore.sources : await sourcesStore.load();
  if (!list.length) {
    serverConnectOpen.value = true;
  } else {
    serverOpen.value = true;
  }
}

function onServerConnected(sourceId: string): void {
  sourcesStore.selectedId = sourceId;
  serverOpen.value = true;
}

function openServerWorkspaceTab(payload: { sourceId: string; parentId: string; sourceName: string; dirName: string }): void {
  workspace.open({
    kind: "server-dir",
    sourceId: payload.sourceId,
    parentId: payload.parentId,
    sourceLabel: payload.sourceName,
    dirLabel: payload.dirName,
  });
  serverOpen.value = false;
  navigate("/?view=global");
}

function openServerPanelFor(sourceId: string): void {
  if (!sourceId) {
    void openServerEntry();
    return;
  }
  sourcesStore.selectedId = sourceId;
  serverOpen.value = true;
}
const scroll: Record<string, number> = {};
let previous = "";
let navigation = 0;
let stream: EventSource | undefined;
let eventTimer: ReturnType<typeof setTimeout> | undefined;

let inboundToken = 0;
watch(() => companies.contextGeneration, () => { modules.inbound = null; }, { flush: "sync" });
// Strip transient input after binding it to the actual company. A later history visit,
// list refresh or ordinary query change must not replay it or recreate any editor.
watch([() => route.fullPath, () => companies.contextInitialized], () => {
  const query = { ...route.query };
  const id = query.companyId ?? query.company_id;
  let consumed = false;
  if (companies.contextInitialized && typeof id === "string") {
    if (!companies.selectCompany(id)) companies.clearSelection();
    delete query.companyId;
    delete query.company_id;
    consumed = true;
  }
  if (query.feedback === "1") {
    openFeedback();
    delete query.feedback;
    consumed = true;
  }
  if (route.name !== "documents") modules.inbound = null;
  else if (query.batch === "inbound" && companies.contextInitialized) {
    const list = companies.list!;
    const owner = companies.companies.find(item => item.id === list.monitored_company_id && item.monitored && item.monitored_subdir_key);
    let target = "";
    try { target = JSON.parse(sessionStorage.getItem("invoicehub.inbound-selection") || "null")?.target_id; } catch { /* invalid selection */ }
    if (owner && target && target === list.target_id && companies.selectCompany(owner.id)) {
      modules.inbound = { companyId: owner.id, targetId: target, generation: companies.contextGeneration, token: ++inboundToken };
    } else {
      toast("批量入库的监控目录不匹配，请重新勾选。", "error");
    }
    delete query.batch;
    delete query.batch_token;
    consumed = true;
  }
  if (consumed) void router.replace({ path: route.path, hash: route.hash, query });
}, { immediate: true });

watch([() => page.value.view, () => companies.selectedId, () => route.query.view], ([view, id], old) => {
  if (route.name === "temporary") return;
  if (route.query.view !== "global") workspace.globalOpen = false;
  if (!id || globalModule.value || workspace.globalOpen) return;
  if (!tabPage.value) { hosts.value.add(id); return; }
  if (view === "projects") workspace.openCompanySection(id, "projects");
  else if (view === "home") {
    if (workspace.suppressNextAutoOpen) {
      workspace.suppressNextAutoOpen = false;
    } else if (!workspace.pendingCompanySection && (!workspace.seeded || old[0] !== view)) {
      workspace.openCompanySection(id, "overview");
    }
  } else if (
    view === "data"
    && !workspace.pendingCompanySection
    && (!workspace.active || workspace.active.kind === "compare" || (workspace.active.kind === "company" && old[0] !== "data"))
  ) {
    workspace.openCompanySection(id, "directories");
  }
}, { immediate: true });
watch(() => companies.companies, list => {
  for (const id of hosts.value) if (!list.some(item => item.id === id)) {
    hosts.value.delete(id);
    delete modules.book[id];
  }
});
watch(() => route.fullPath, async () => {
  closeTools();
  const name = String(route.name ?? "home");
  if (previous) scroll[previous] = window.scrollY;
  previous = name;
  modules.visits.add(name);
  const turn = ++navigation;
  await nextTick();
  if (turn === navigation) {
    window.scrollTo(0, scroll[name] ?? 0);
    if (name === "settings" && route.hash) void scrollSettingsToTop();
  }
}, { immediate: true });

const updateAvailable = computed(() => system.updateAvailable);
const sponsorOpen = ref(false);
const sponsorBtnRef = ref<HTMLButtonElement | null>(null);
const sponsorPeekOpen = ref(false);
const sponsorPeekPos = ref<{ top: number; left: number }>({ top: 0, left: 78 });
const sponsorDeveloperName = computed(() => system.about?.developer?.name || "手冻僵的Fallen");

function showSponsorPeek(): void {
  if (typeof window !== "undefined" && window.innerWidth <= 760) return;
  const rect = sponsorBtnRef.value?.getBoundingClientRect();
  if (!rect) return;
  sponsorPeekPos.value = {
    top: Math.round(rect.top + rect.height / 2),
    left: Math.round(rect.right + 10),
  };
  sponsorPeekOpen.value = true;
}

function hideSponsorPeek(): void {
  sponsorPeekOpen.value = false;
}

function openSponsorModal(): void {
  sponsorPeekOpen.value = false;
  sponsorOpen.value = true;
}
const updateLinkTitle = computed(() => {
  const update = system.about?.update;
  if (update?.status === "available") {
    return `发现可升级版本${update.latest_version ? ` v${update.latest_version}` : ""} · 点击前往设置 › 关于`;
  }
  const version = system.about?.product?.version || system.health?.product_version;
  if (update?.status === "up_to_date") {
    return `当前已是最新版${version ? ` v${version}` : ""} · 点击查看关于与更新`;
  }
  return `设置 › 关于与检查更新${version ? `（当前 v${version}）` : ""}`;
});

async function scrollSettingsToTop(): Promise<void> {
  await nextTick();
  const container = document.querySelector<HTMLElement>(".workspace-module--settings");
  if (container && typeof container.scrollTo === "function") {
    container.scrollTo({ top: 0 });
  }
}

async function onUpdateLinkClick(event: MouseEvent): Promise<void> {
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  const target = `/settings${recovery.value ? "?no_skin=1" : ""}#about`;
  if (route.fullPath === target) {
    modules.open("settings", target);
  } else {
    await router.push({ name: "settings", hash: "#about", query: recovery.value ? { no_skin: "1" } : {} });
  }
  await scrollSettingsToTop();
}

function navigate(path: string): void {
  const destination = workspaceDestination(path);
  if (destination === null) return;
  const url = new URL(destination, location.origin);
  // The authenticated settings frame requests an outer modal; do not replace its document/drafts.
  if (url.pathname === "/settings" && url.searchParams.get("feedback") === "1") { openFeedback(); return; }
  if (recovery.value) url.searchParams.set("no_skin", "1");
  const nextTarget = `${url.pathname}${url.search}${url.hash}`;
  if (route.fullPath === nextTarget && url.pathname === "/settings" && url.hash) {
    modules.open("settings", nextTarget);
    void scrollSettingsToTop();
  }
  void router.push(nextTarget);
}
function handoff(event: Event): void {
  const detail = (event as CustomEvent).detail;
  if (typeof detail?.path === "string") navigate(detail.path);
}
function syncFrames(): void { window.dispatchEvent(new Event("workspace:appearance-sync")); }
function refreshData(): void {
  clearTimeout(eventTimer);
  eventTimer = setTimeout(() => {
    void system.refresh(); void companies.load(); void notifications.load(); void agents.loadApprovals(true);
    window.dispatchEvent(new Event("workspace:invoices-updated"));
  }, 180);
}
function onGlobalKeydown(event: KeyboardEvent): void {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    workspace.openGlobalSearch();
    return;
  }
  if (!event.metaKey && !event.ctrlKey && !event.altKey && !event.isComposing && event.key === "?") {
    const target = event.target as HTMLElement | null;
    const isEditable = Boolean(
      target && (
        target.tagName === "INPUT"
        || target.tagName === "TEXTAREA"
        || target.tagName === "SELECT"
        || target.isContentEditable
      ),
    );
    if (!isEditable) {
      event.preventDefault();
      if (guide.atlasOpen.value) {
        guide.closeAtlas(true);
      } else {
        const modId = resolveGuideModuleId(shown.value, route.query, workspace.tabs.length > 0);
        guide.openAtlas(modId);
      }
    }
  }
}

function onGuideNavigate(path: string, section?: "overview" | "directories"): void {
  if (section && companies.selectedId) {
    workspace.openCompanySection(companies.selectedId, section);
  }
  navigate(path);
}

function onGuideOpenFolder(key: FolderRole): void {
  if (!companies.selectedId) return;
  workspace.open({ kind: "directory", companyId: companies.selectedId, dirKey: key });
  navigate("/data");
}

watch(
  () => [companies.contextGeneration, companies.selected ? companySourceKey(companies.selected) : null] as const,
  ([gen, srcKey]) => {
    guide.handleWorkspaceContextChange(gen, srcKey);
  },
);
onMounted(() => {
  guide.bindGuideNavigator({
    navigate: async (path, section) => {
      if (section && companies.selectedId) {
        workspace.openCompanySection(companies.selectedId, section);
      }
      navigate(path);
    },
    getContext: () => {
      const sel = companies.selected;
      const remoteOnly = Boolean(
        sel && sel.subdirs?.length && sel.subdirs.every((d) => d.source_kind === "server_source"),
      );
      return {
        companyId: companies.selectedId,
        contextGeneration: companies.contextGeneration,
        sourceKey: sel ? companySourceKey(sel) : null,
        path: route.fullPath,
        tabId: workspace.activeId,
        hasCompanies: companies.companies.length > 0,
        companyRemoteOnly: remoteOnly,
      };
    },
  });
  void system.refresh();
  void notifications.load();
  void notifications.refreshAppIcon();
  void agents.loadApprovals(true);
  window.addEventListener("workspace:navigate", handoff);
  window.addEventListener("keydown", onGlobalKeydown);
  window.addEventListener("resize", closeTools);
  window.addEventListener("mousedown", onDocumentPointerDown);
  // One outer stream keeps the home cache and monitor identity current. Hidden
  // classic views pause their own transports, leaving at most two active SSEs.
  if (typeof EventSource === "function") {
    stream = new EventSource("/api/v1/events/stream");
    let opened = false;
    stream.onopen = () => {
      eventError.value = false;
      if (opened) refreshData();
      // A different tab may save between HTML injection and the first SSE cursor.
      void notifications.refreshAppIcon();
      opened = true;
    };
    stream.onerror = () => { eventError.value = true; };
    for (const type of ["settings.watch_dir_updated", "monitor.started", "monitor.stopped", "monitor.sync_completed", "bridge.rebuild_completed", "invoice.changed", "cost_analysis.updated", "updates.checked"]) stream.addEventListener(type, refreshData);
    stream.addEventListener("app_icon.updated", () => { void notifications.refreshAppIcon(); });
    stream.addEventListener("notification.created", (event) => {
      notifications.onNotificationEvent((event as MessageEvent).data || "{}");
    });
    stream.addEventListener("notifications.read", () => {
      void notifications.load();
    });
    for (const type of ["agent.prompt_requested", "agent.prompt_resolved"]) {
      stream.addEventListener(type, () => {
        void agents.loadApprovals(true);
        if (agents.activityOpen) void agents.loadActivity(true);
      });
    }
    for (const type of ["agent.session_opened", "agent.session_closed", "agent.tool_called"]) {
      stream.addEventListener(type, () => {
        if (agents.activityOpen) void agents.loadActivity(true);
      });
    }
    stream.addEventListener("company.data_refreshed", (event) => {
      try {
        const parsed = JSON.parse((event as MessageEvent).data || "{}");
        const companyId = parsed?.payload?.company_id;
        if (typeof companyId === "string" && companyId) {
          window.dispatchEvent(new CustomEvent("workspace:company-refreshed", { detail: { companyId } }));
        }
      } catch {
        // Ignore malformed SSE payload; polling already updates state.
      }
    });
  }
});
onBeforeUnmount(() => {
  guide.bindGuideNavigator(null);
  ++navigation;
  stream?.close();
  clearTimeout(eventTimer);
  clearTimeout(brandClickTimer);
  window.removeEventListener("resize", closeTools);
  window.removeEventListener("workspace:navigate", handoff);
  window.removeEventListener("keydown", onGlobalKeydown);
  window.removeEventListener("mousedown", onDocumentPointerDown);
});

let brandClickTimer: ReturnType<typeof setTimeout> | undefined;

// Single click on top-left "hi." (debounced so double-click cancels it cleanly) clears
// open workspace tabs and returns to the Home Start screen (tax calendar + Markdown tasks),
// offering a 7s Undo snackbar so accidental clicks can be reversed in one click.
function clearTabsToHomeStart(): void {
  const snapshot = workspace.clearTabs();
  const clearedCount = snapshot.entries.reduce((sum, entry) => sum + entry.tabs.length, 0);
  const goingHome = route.name !== "home" || Boolean(route.query.view);
  if (goingHome) {
    workspace.suppressNextAutoOpen = true;
    void router.push({ path: "/", query: recovery.value ? { no_skin: "1" } : {} });
  }
  if (clearedCount > 0) {
    showUndoSnackbar(`已清空 ${clearedCount} 个标签页，回到首页`, () => {
      workspace.restoreTabs(snapshot);
    });
  } else if (!goingHome) {
    toast("当前已在首页（暂无已打开标签页）");
  }
}

function onBrandClick(): void {
  clearTimeout(brandClickTimer);
  brandClickTimer = setTimeout(() => {
    brandClickTimer = undefined;
    clearTabsToHomeStart();
  }, 240);
}

// Double click cancels the pending single-click tab clear and rebuilds only the active
// home tab or module context and rereads its data. Other cached views remain untouched.
function refreshPage(): void {
  clearTimeout(brandClickTimer);
  brandClickTimer = undefined;
  void system.refresh();
  if (route.name === "temporary" || globalModule.value) modules.reload(String(route.name));
  else if (tabPage.value) {
    if (workspace.tabs.length) {
      workspace.refreshActive();
    } else {
      window.dispatchEvent(new Event("workspace:home-start-refresh"));
    }
    void companies.load();
    scroll.home = 0; window.scrollTo(0, 0);
  } else if (companies.selectedId) {
    const view = page.value.view;
    modules.reload(companies.selectedId + ":" + (["stock", "inventory", "deduction", "payable"].includes(view) ? "compare" : view));
  }
}
function focusModalFrame(): void { document.querySelector<HTMLIFrameElement>(".module-frame--modal")?.focus(); }
// Power opens the shell's own confirm in place (prototype); it no longer switches to Settings.
const shutdownOpen = ref(false);
// Registration result goes to a toast (prototype feedback) and the new company opens as a home tab.
// Registering an existing folder also starts a background read-only scan so invoice data is ready to view
// immediately without switching the active monitored directory.
function onCompanyCreated(mode: "existing" | "new", count: number): void {
  workspace.createOpen = false;
  const id = companies.selectedId;
  if (!id) return;
  toast(
    mode === "new"
      ? `已登记新工作区，按计划创建了 ${count} 个子目录。到「资料」查看文件放置说明，监控目录保持不变。`
      : `已登记。识别到 ${count} 个已有子目录，可到「资料」查看发票读取状态。`,
  );
  workspace.open({ kind: "company", companyId: id });
  navigate("/");
  if (mode === "existing") void companies.refreshData(id, { silent: true });
}
function showShutdown(): void { shutdownOpen.value = true; }
</script>

<template>
  <div class="shell" @open-sponsor="openSponsorModal" :class="{ 'shell--module': classic, 'shell--sidebar-open': sidebarOpen }" :style="{ '--ws-sidebar': `${workspace.sidebarWidth}px` }">
    <nav class="rail" aria-label="模块">
      <span
        class="brand"
        data-guide-anchor="rail-brand"
        :class="{ 'brand--custom-icon': Boolean(railBrandIconUrl) }"
        :data-app-icon="notifications.selectedIcon || 'website'"
        role="button"
        tabindex="0"
        aria-label="单击清空标签页回首页，双击刷新本页"
        v-tooltip="'单击：清空标签页回首页 · 双击：刷新本页'"
        @click="onBrandClick"
        @dblclick="refreshPage"
        @keydown.enter.prevent="clearTabsToHomeStart"
        @keydown.space.prevent="clearTabsToHomeStart"
      ><img v-if="railBrandIconUrl" class="brand__img" :src="railBrandIconUrl" alt="InvoiceHub" draggable="false"><template v-else>hi.</template></span>
      <template v-for="item in PILLARS" :key="item.id">
        <RouterLink class="rail-link" exact-active-class="route-match"
          :data-guide-anchor="`pillar-${item.id}`"
          :class="{ 'router-link-exact-active': page.pillar === item.id }"
          :to="{ path: item.path, query: recovery ? { no_skin: '1' } : {} }"
          @click="sidebarOpen = false"><WorkspaceIcon :name="item.icon" />{{ item.label }}</RouterLink>
        <RouterLink v-if="item.id === 'home'"
          :to="{ name: 'temporary', query: recovery ? { no_skin: '1' } : {} }"
          class="rail-link rail-link--tool"
          data-guide-anchor="rail-temporary"
          v-tooltip="'识别零散发票，不写入任何公司档案'"
          aria-haspopup="dialog"
          @click="sidebarOpen = false"><WorkspaceIcon name="temp" />临时识别</RouterLink>
      </template>
      <span class="rail-sep" aria-hidden="true" />
      <button ref="toolsAnchor" class="rail-link" data-guide-anchor="rail-tools" :class="{ 'router-link-exact-active': page.pillar === 'tools' }"
        type="button" aria-haspopup="menu" :aria-expanded="toolsOpen" @click="toggleTools" @keydown.down.prevent="toggleTools">
        <WorkspaceIcon name="more" />工具
      </button>
      <RouterLink class="rail-link" data-guide-anchor="rail-settings" :to="{ path: '/settings', query: recovery ? { no_skin: '1' } : {} }"><WorkspaceIcon name="gear" />设置</RouterLink>
      <div class="rail-bottom">
      <button
        ref="sponsorBtnRef"
        type="button"
        class="rail-sponsor"
        aria-label="请作者喝杯咖啡"
        aria-haspopup="dialog"
        @mouseenter="showSponsorPeek"
        @mouseleave="hideSponsorPeek"
        @focus="showSponsorPeek"
        @blur="hideSponsorPeek"
        @click="openSponsorModal"
      >
        <HotCoffeeCup size="rail" :paused="sponsorOpen || sponsorPeekOpen" />
      </button>
      <AppearanceToggle ref="appearance" :recovery="recovery" @changed="syncFrames" />
      <RouterLink
        v-if="updateAvailable"
        class="rail-link rail-link--update rail-link--update-available"
        :to="{ name: 'settings', hash: '#about', query: recovery ? { no_skin: '1' } : {} }"
        v-tooltip="updateLinkTitle"
        aria-label="发现可升级版本，前往关于与更新"
        @click="onUpdateLinkClick"
      ><WorkspaceIcon name="up" /></RouterLink>
      <button class="rail-power" type="button" aria-label="关闭系统" v-tooltip="'关闭系统'" @click="showShutdown">
        <span class="rail-power__dot" aria-hidden="true" />
        <WorkspaceIcon name="power" />
      </button>
      </div>
    </nav>
    <WorkspaceSidebar @opened="sidebarOpen = false" @server="openServerEntry" @keydown.escape="sidebarOpen = false" />
    <div v-if="sidebarOpen" class="ws-backdrop" aria-hidden="true" @click="sidebarOpen = false" />
    <!-- Matches the active classic dialog's in-frame backdrop; the frame itself sits above it. -->
    <div v-if="classic && moduleDimmed" class="ws-module-scrim" aria-hidden="true" @click="focusModalFrame" />
    <main class="content" :class="{ 'content--home': tabPage, 'content--module': classic }">
      <button v-if="!tabPage || needsChoice" class="ws-sidebar-toggle module-sidebar-toggle" type="button" :aria-expanded="sidebarOpen" @click="sidebarOpen = !sidebarOpen"><WorkspaceIcon name="building" />公司与目录</button>
      <p v-if="system.error" class="banner banner--error" role="alert">{{ system.error }}</p>
      <p v-if="eventError" class="banner banner--note" role="status">系统事件连接已断开，正在重连；当前页面保留上次状态。</p>
      <section v-if="needsChoice" class="company-wall" aria-label="选择要处理的公司">
        <h2>选择要处理的公司</h2>
        <p v-if="companies.error" role="alert">{{ companies.error }}</p>
        <p v-else class="muted">切换公司不会改变当前监控目录。</p>
        <div class="company-wall__grid">
          <button v-for="item in companies.companies" :key="item.id" type="button" @click="companies.selectCompany(item.id)">
            <WorkspaceIcon name="building" /> {{ item.name }} <span class="tag">{{ item.current_taxpayer_label }}</span>
          </button>
          <button type="button" class="ghost" @click="workspace.createOpen = true">＋ 添加公司资料夹</button>
        </div>
      </section>
      <HomeView v-show="tabPage && !needsChoice" :active="tabPage && !needsChoice" :sidebar-open="sidebarOpen" @toggle-sidebar="sidebarOpen = !sidebarOpen" @open-server-panel="openServerPanelFor" />
      <template v-for="item in companies.companies" :key="item.id">
        <CompanyBusinessHost v-if="hosts.has(item.id)" v-show="!globalModule && classic && item.id === companies.selectedId"
          :company="item" :active="!globalModule && classic && item.id === companies.selectedId"
          :view="page.view" :label="page.label" :recovery="recovery"
          :relation="route.query.side === 'receivable' && page.view === 'payable' ? 'receivable' : undefined"
          :review-month="typeof route.params.month === 'string' ? route.params.month : ''"
          :review-kind="typeof route.params.kind === 'string' ? route.params.kind : ''"
          :review-until="typeof route.query.until === 'string' ? route.query.until : ''"
          :review-keyword="typeof route.query.q === 'string' ? route.query.q : ''"
          :review-from="typeof route.query.from === 'string' ? route.query.from : ''"
          @navigate="navigate" @state-changed="refreshData" />
      </template>
      <!-- Kept mounted (v-show inside the dialog host) so the queue and settings draft survive closing. -->
      <WsModal v-if="modules.visits.has('temporary')" :open="route.name === 'temporary'" :escape="false" title="临时识别" subtitle="识别零散发票，结果只在本窗口，不写入任何公司档案。" :wide="true" @close="closeTemporary">
        <TemporaryRecognitionView :active="route.name === 'temporary'" :refresh="modules.refresh.temporary ?? 0" @exit="closeTemporary" />
      </WsModal>
      <template v-for="item in MODULES" :key="item.id">
        <WorkspaceModule v-if="(item.id === 'ocr' || item.id === 'settings') && modules.visits.has(item.id)" v-show="shown === item.id" :module="item.id" :path="item.path" :label="item.label" :active="shown === item.id" :recovery="recovery" @navigate="navigate" @appearance="appearance?.syncFromServer()" @state-changed="refreshData" @open-feedback="openFeedback" @open-server-connect="serverConnectOpen = true" @open-server-panel="openServerPanelFor" />
      </template>
      <TaxKnowledgeBase
        v-if="modules.visits.has('tax-kb')" :key="modules.refresh['tax-kb'] ?? 0"
        v-show="shown === 'tax-kb'"
        @open-settings="navigate('/settings#tax-kb')"
      />
      <ServerSourcesPanel
        :open="serverOpen"
        @close="serverOpen = false"
        @open-connect="serverConnectOpen = true"
        @open-workspace="openServerWorkspaceTab"
      />
    </main>
    <ShutdownDialog v-if="shutdownOpen" @close="shutdownOpen = false" />
    <FeedbackDialog v-if="feedbackVisited" :open="feedbackOpen" :initial-kind="feedbackKind" @close="closeFeedback" />
    <SponsorModal v-if="sponsorOpen" :companion-days="system.about?.companion?.days" :developer-name="sponsorDeveloperName" @close="sponsorOpen = false" />
    <ServerConnectModal :open="serverConnectOpen" @close="serverConnectOpen = false" @connected="onServerConnected" />
    <WsModal v-if="workspace.createOpen" title="添加公司资料夹" subtitle="登记已有公司资料夹，或在空位置新建标准工作区。" @close="workspace.createOpen = false">
      <CompanyCreateForm @created="onCompanyCreated" @cancel="workspace.createOpen = false" />
    </WsModal>
    <WorkspaceSearchModal
      v-if="workspace.globalSearchOpen"
      @close="workspace.globalSearchOpen = false"
      @navigate-home="navigate('/data')"
    />
    <Teleport to="body">
      <div
        v-if="sponsorPeekOpen && !sponsorOpen"
        class="rail-sponsor-peek"
        role="tooltip"
        :style="{ top: `${sponsorPeekPos.top}px`, left: `${sponsorPeekPos.left}px` }"
      >
        <span class="rail-sponsor-peek__title">请作者喝杯热咖啡</span>
        <span class="rail-sponsor-peek__sep" aria-hidden="true">·</span>
        <span class="rail-sponsor-peek__price">¥9.9 起</span>
        <span class="rail-sponsor-peek__arrow" aria-hidden="true">→</span>
      </div>
    </Teleport>
    <Teleport to="body">
      <div v-if="toolsOpen" ref="toolsMenu" class="rail-tools-menu" role="menu" aria-label="工具"
        :style="{ top: toolsPos.top + 'px', left: toolsPos.left + 'px' }" @keydown="onToolsKeydown" @click="closeTools">
        <button type="button" role="menuitem" @click="navigate('/ocr')">单文件 OCR</button>
        <button type="button" role="menuitem" @click="navigate('/bookkeeping?workflow=etax-readonly')">电税只读核对</button>
        <button type="button" role="menuitem" @click="navigate('/settings#agent')">Agent 与 MCP</button>
        <button type="button" role="menuitem" class="tools-coffee" @click="openSponsorModal">请作者喝杯咖啡</button>
      </div>
    </Teleport>
    <AgentApprovalModal />
    <AgentActivityModal @open-settings="agents.closeActivity(); navigate('/settings#agent')" />
    <VisualAtlas
      :open="guide.atlasOpen.value"
      :company="companies.selected"
      @close="guide.closeAtlas(true)"
      @navigate="onGuideNavigate"
      @open-folder="onGuideOpenFolder"
    />
    <SpotlightTour />
    <div v-if="toastMessage" :key="toastMessage.id" class="ws-toast" :class="{ 'ws-toast--error': toastMessage.tone === 'error' }" role="status">{{ toastMessage.text }}</div>
    <div
      v-if="snackbarState"
      :key="snackbarState.id"
      class="ws-snackbar"
      role="status"
      aria-live="polite"
      @mouseenter="pauseSnackbarTimer"
      @mouseleave="resumeSnackbarTimer"
    >
      <span class="ws-snackbar__text">{{ snackbarState.text }}</span>
      <button
        v-if="snackbarState.canUndo"
        type="button"
        class="ws-snackbar__undo"
        :disabled="snackbarState.busy"
        :aria-busy="snackbarState.busy"
        @click="triggerSnackbarUndo"
      >{{ snackbarState.busy ? "撤销中…" : snackbarState.undoLabel }}</button>
    </div>
    <StickyHorizontalScrollbars v-if="workspace.stickyHScroll" />
  </div>
</template>
