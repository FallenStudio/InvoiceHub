<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import AppearanceToggle from "./components/AppearanceToggle.vue";
import WorkspaceIcon from "./components/WorkspaceIcon.vue";
import WorkspaceSidebar from "./components/WorkspaceSidebar.vue";
import WorkspaceModule from "./components/WorkspaceModule.vue";
import HomeView from "./views/HomeView.vue";
import TaxKnowledgeBase from "./components/TaxKnowledgeBase.vue";
import TemporaryRecognitionView from "./views/TemporaryRecognitionView.vue";
import { skinBypassRequested } from "./appearance";
import {
  AUTOMATION_WORKFLOWS,
  MODULES,
  moduleForPath,
  parseAutomationWorkflow,
  workspaceDestination,
  type AutomationWorkflowId,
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
import { useSourcesStore } from "./stores/sources";
import { useNotificationsStore } from "./stores/notifications";
import { toast, toastMessage } from "./toast";
import { vTooltip } from "./tooltip";
import {
  pauseSnackbarTimer,
  resumeSnackbarTimer,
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
const route = useRoute();
const router = useRouter();
const recovery = computed(() => skinBypassRequested(route.query.no_skin));
const classicHref = (href: string) => recovery.value ? `${href}?no_skin=1` : href;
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

// Automation rail dropdown menu (AUTO-01): teleported to <body> so .rail scroll never clips it.
// Distinguishes hover-open from click-pinned so moving the pointer onto the caret and clicking
// pins the menu open instead of immediately toggling it shut.
const autoMenuOpen = ref(false);
const autoMenuPinned = ref(false);
const autoMenuPos = ref<{ top: number; left: number }>({ top: 180, left: 76 });
const autoAnchorRef = ref<HTMLElement | null>(null);
const autoMenuRef = ref<HTMLElement | null>(null);
let autoHoverTimer: ReturnType<typeof setTimeout> | undefined;
const currentAutomationWorkflow = computed<AutomationWorkflowId>(() =>
  shown.value === "bookkeeping" ? parseAutomationWorkflow(route.query.workflow) : "bookkeeping",
);

function positionAutoMenu(): void {
  const rect = autoAnchorRef.value?.getBoundingClientRect();
  if (!rect) return;
  const menuWidth = 264;
  const menuHeight = 310;
  const vw = window.innerWidth || 1280;
  const vh = window.innerHeight || 800;
  const left = Math.min(Math.max(8, rect.right + 6), Math.max(8, vw - menuWidth - 8));
  const top = Math.min(Math.max(8, rect.top), Math.max(8, vh - menuHeight - 8));
  autoMenuPos.value = { top, left };
}

function closeAutoMenu(): void {
  clearTimeout(autoHoverTimer);
  autoMenuOpen.value = false;
  autoMenuPinned.value = false;
}

function openAutoMenu(focusFirst = false, pinned = false): void {
  clearTimeout(autoHoverTimer);
  positionAutoMenu();
  autoMenuOpen.value = true;
  if (pinned) autoMenuPinned.value = true;
  if (focusFirst) {
    void nextTick(() => {
      autoMenuRef.value?.querySelector<HTMLButtonElement>('[role="menuitem"]')?.focus();
    });
  }
}

function scheduleCloseAutoMenu(): void {
  if (autoMenuPinned.value) return;
  clearTimeout(autoHoverTimer);
  autoHoverTimer = setTimeout(() => {
    if (!autoMenuPinned.value) autoMenuOpen.value = false;
  }, 160);
}

function toggleAutoMenu(): void {
  if (autoMenuOpen.value && autoMenuPinned.value) {
    closeAutoMenu();
  } else {
    openAutoMenu(true, true);
  }
}

function selectAutomationFromMenu(wfId: AutomationWorkflowId): void {
  closeAutoMenu();
  const query: Record<string, string> = {};
  if (recovery.value) query.no_skin = "1";
  if (wfId !== "bookkeeping") query.workflow = wfId;
  const target = wfId === "bookkeeping"
    ? `/bookkeeping${recovery.value ? "?no_skin=1" : ""}`
    : `/bookkeeping?workflow=${wfId}${recovery.value ? "&no_skin=1" : ""}`;
  modules.open("bookkeeping", target);
  void router.push({ name: "bookkeeping", query });
}

function onAutoMenuKeydown(event: KeyboardEvent): void {
  if (event.key === "Escape") {
    event.preventDefault();
    closeAutoMenu();
    autoAnchorRef.value?.querySelector<HTMLElement>("a,button")?.focus();
    return;
  }
  if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
  event.preventDefault();
  const items = Array.from(autoMenuRef.value?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]') ?? []);
  if (!items.length) return;
  const current = items.indexOf(document.activeElement as HTMLButtonElement);
  const next = event.key === "ArrowDown"
    ? (current + 1 + items.length) % items.length
    : (current - 1 + items.length) % items.length;
  items[next]?.focus();
}

function onDocumentPointerDown(event: MouseEvent): void {
  if (!autoMenuOpen.value) return;
  const target = event.target as Node | null;
  if (!target) return;
  if (autoAnchorRef.value?.contains(target) || autoMenuRef.value?.contains(target)) return;
  closeAutoMenu();
}

function onRailAgentClick(): void {
  if (agents.pendingApprovalCount > 0) {
    agents.showApprovalsModal();
  } else {
    agents.openActivity();
  }
}

const agentRailTooltip = computed(() => {
  if (agents.pendingApprovalCount > 0) {
    return `${agents.pendingApprovalCount} 条待确认 Agent 请求 · 点击立即审批`;
  }
  return "Agent 活动审计与审批状态（设置 › Agent 与 MCP 管理配对与规则）";
});
function closeTemporary(): void { void router.push(underlay.value.path); }
const classic = computed(() => MODULES.some((item) => item.id === shown.value));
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
watch(() => route.query.feedback, (value) => { if (value === "1") openFeedback(); }, { immediate: true });
function closeFeedback(): void {
  feedbackOpen.value = false;
  if (route.query.feedback) { const query = { ...route.query }; delete query.feedback; void router.replace({ query }); }
}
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
  if (route.name !== "home") navigate("/");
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

watch(() => route.fullPath, async () => {
  const name = String(route.name ?? "home");
  if (previous) scroll[previous] = window.scrollY;
  previous = name;
  modules.visits.add(name);
  const item = MODULES.find((entry) => entry.id === name);
  if (item && (route.hash || Object.keys(route.query).some((key) => key !== "no_skin"))) {
    const url = new URL(item.path, location.origin);
    for (const [key, value] of Object.entries(route.query)) if (typeof value === "string" && key !== "feedback") url.searchParams.set(key, value);
    url.hash = route.hash;
    modules.open(item.id, `${url.pathname}${url.search}${url.hash}`);
  }
  const turn = ++navigation;
  await nextTick();
  if (turn === navigation) {
    window.scrollTo(0, scroll[name] ?? 0);
    if (name === "settings" && route.hash) void scrollSettingsToTop();
  }
}, { immediate: true });

const updateAvailable = computed(() => system.updateAvailable);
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

function navigate(path: string, force = false): void {
  const destination = workspaceDestination(path);
  if (destination === null) return;
  const url = new URL(destination, location.origin);
  // The authenticated settings frame requests an outer modal; do not replace its document/drafts.
  if (url.pathname === "/settings" && url.searchParams.get("feedback") === "1") { openFeedback(); return; }
  if (recovery.value) url.searchParams.set("no_skin", "1");
  const item = moduleForPath(url.pathname);
  const nextTarget = `${url.pathname}${url.search}${url.hash}`;
  if (item && force) {
    // Batch inbound handoff targets the active monitored directory; make sure the Documents
    // module has that company selected so the embedded classic frame is visible immediately.
    if (item.id === "documents" && url.searchParams.get("batch") === "inbound") {
      const monitored = companies.companies.find((entry) => entry.monitored);
      if (monitored) {
        modules.select("documents", {
          kind: monitored.monitored_subdir_key ? "directory" : "company",
          companyId: monitored.id,
          dirKey: monitored.monitored_subdir_key ?? undefined,
        });
      }
    }
    modules.open(item.id, nextTarget);
    void router.push({ name: item.id, query: recovery.value ? { no_skin: "1" } : {} });
  } else {
    // Returning from an in-frame subpage (e.g. /skins -> /settings#appearance) can match
    // the outer route's current fullPath; push modules.open explicitly so it is never a no-op.
    if (item && route.fullPath === nextTarget) {
      modules.open(item.id, nextTarget);
      if (item.id === "settings" && url.hash) void scrollSettingsToTop();
    }
    void router.push(nextTarget);
  }
}
function handoff(event: Event): void {
  const detail = (event as CustomEvent).detail;
  if (typeof detail?.path === "string") navigate(detail.path, detail.refresh === true);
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
  }
}
onMounted(() => {
  void system.refresh();
  void notifications.load();
  void notifications.refreshAppIcon();
  void agents.loadApprovals(true);
  window.addEventListener("workspace:navigate", handoff);
  window.addEventListener("keydown", onGlobalKeydown);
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
  ++navigation;
  stream?.close();
  clearTimeout(eventTimer);
  clearTimeout(autoHoverTimer);
  window.removeEventListener("workspace:navigate", handoff);
  window.removeEventListener("keydown", onGlobalKeydown);
  window.removeEventListener("mousedown", onDocumentPointerDown);
});

// Double click rebuilds only the active home tab or module context and rereads
// its data. Other cached views and anything already saved remain untouched.
function refreshPage(): void {
  void system.refresh();
  if (route.name === "home") {
    workspace.refreshActive();
    void companies.load();
    scroll.home = 0; window.scrollTo(0, 0);
  } else modules.reload(String(route.name));
}
function focusModalFrame(): void { document.querySelector<HTMLIFrameElement>(".module-frame--modal")?.focus(); }
// Power opens the shell's own confirm in place (prototype); it no longer switches to Settings.
const shutdownOpen = ref(false);
// Registration result goes to a toast (prototype feedback) and the new company opens as a home tab.
// Registering an existing folder also starts a background read-only scan so invoice data is ready to view
// immediately without switching the active monitored directory.
function onCompanyCreated(sources: Record<string, string>): void {
  workspace.createOpen = false;
  const id = companies.selectedId;
  if (!id) return;
  const created = Object.values(sources).filter((value) => value === "created").length;
  const detected = Object.values(sources).filter((value) => value === "detected" || value === "standard").length;
  const isNewWorkspace = created > 0 && detected === 0;
  toast(
    isNewWorkspace
      ? "已新建工作区并登记，六类空目录已创建；当前监控目录保持不变。"
      : `已登记。识别到 ${detected} 个已有子目录，正在后台读取发票数据…`,
  );
  workspace.open({ kind: "company", companyId: id });
  if (route.name !== "home") navigate("/");
  if (!isNewWorkspace) void companies.refreshData(id, { silent: true });
}
function showShutdown(): void { shutdownOpen.value = true; }
</script>

<template>
  <div class="shell" :class="{ 'shell--module': classic, 'shell--sidebar-open': sidebarOpen }" :style="{ '--ws-sidebar': `${workspace.sidebarWidth}px` }">
    <nav class="rail" aria-label="模块">
      <span
        class="brand"
        :class="{ 'brand--custom-icon': Boolean(railBrandIconUrl) }"
        :data-app-icon="notifications.selectedIcon || 'website'"
        v-tooltip="'双击：只刷新本页'"
        @dblclick="refreshPage"
      ><img v-if="railBrandIconUrl" class="brand__img" :src="railBrandIconUrl" alt="InvoiceHub" draggable="false"><template v-else>hi.</template></span>
      <RouterLink :to="{ path: '/', query: recovery ? { no_skin: '1' } : {} }" class="rail-link"><WorkspaceIcon name="home" />首页</RouterLink>
      <RouterLink :to="{ name: 'temporary', query: recovery ? { no_skin: '1' } : {} }" class="rail-link rail-link--tool" v-tooltip="'识别零散发票，不写入任何公司档案'" aria-haspopup="dialog"><WorkspaceIcon name="temp" />临时识别</RouterLink>
      <template v-for="item in MODULES" :key="item.id">
        <span v-if="item.id === 'costs' || item.id === 'settings'" class="rail-sep" aria-hidden="true" />
        <div
          v-if="item.id === 'bookkeeping'"
          :ref="(el) => { if (el) autoAnchorRef = el as HTMLElement; }"
          class="rail-auto-wrap"
          @mouseenter="openAutoMenu(false)"
          @mouseleave="scheduleCloseAutoMenu"
        >
          <RouterLink
            class="rail-link"
            :class="{ 'router-link-exact-active': shown === 'bookkeeping' }"
            :to="{ name: item.id, query: recovery ? { no_skin: '1' } : {} }"
            @keydown.arrow-down.prevent="openAutoMenu(true, true)"
            @click="closeAutoMenu()"
          >
            <WorkspaceIcon :name="item.icon" />{{ item.label }}
          </RouterLink>
          <button
            type="button"
            class="rail-auto-caret"
            aria-label="展开自动化子栏目"
            aria-haspopup="menu"
            :aria-expanded="autoMenuOpen"
            @click.stop="toggleAutoMenu"
          >
            <WorkspaceIcon name="chev" />
          </button>
        </div>
        <RouterLink v-else class="rail-link" :to="{ name: item.id, query: recovery ? { no_skin: '1' } : {} }">
          <WorkspaceIcon :name="item.icon" />{{ item.label }}
        </RouterLink>
      </template>
      <button
        type="button"
        class="rail-link rail-link--agent"
        :class="{ 'rail-link--agent-pending': agents.pendingApprovalCount > 0 }"
        v-tooltip="agentRailTooltip"
        :aria-label="agentRailTooltip"
        @click="onRailAgentClick"
      >
        <WorkspaceIcon name="agent" />Agent
        <span v-if="agents.pendingApprovalCount > 0" class="ws-icon-badge" aria-hidden="true">
          {{ agents.pendingApprovalCount > 99 ? "99+" : agents.pendingApprovalCount }}
        </span>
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
      <a class="rail-link rail-link--classic" :href="classicHref('/')" v-tooltip="'返回经典界面'">经典界面</a>
      <button class="rail-power" type="button" aria-label="关闭系统" v-tooltip="'关闭系统'" @click="showShutdown"><WorkspaceIcon name="power" /></button>
    </nav>
    <WorkspaceSidebar @opened="sidebarOpen = false" @server="openServerEntry" @keydown.escape="sidebarOpen = false" />
    <div v-if="sidebarOpen" class="ws-backdrop" aria-hidden="true" @click="sidebarOpen = false" />
    <!-- Matches the active classic dialog's in-frame backdrop; the frame itself sits above it. -->
    <div v-if="classic && moduleDimmed" class="ws-module-scrim" aria-hidden="true" @click="focusModalFrame" />
    <main class="content" :class="{ 'content--home': shown === 'home', 'content--module': classic }">
      <button v-if="shown !== 'home'" class="ws-sidebar-toggle module-sidebar-toggle" type="button" :aria-expanded="sidebarOpen" @click="sidebarOpen = !sidebarOpen"><WorkspaceIcon name="building" />公司与目录</button>
      <p v-if="system.error" class="banner banner--error" role="alert">{{ system.error }}</p>
      <p v-if="eventError" class="banner banner--note" role="status">系统事件连接已断开，正在重连；当前页面保留上次状态。</p>
      <!-- Attached v-show caches preserve browsing contexts as well as Vue state.
           Home tabs belong only to home; other modules never render its tab strip. -->
      <HomeView v-if="modules.visits.has('home')" v-show="shown === 'home'" :active="shown === 'home'" :sidebar-open="sidebarOpen" @toggle-sidebar="sidebarOpen = !sidebarOpen" @open-server-panel="openServerPanelFor" />
      <!-- Kept mounted (v-show inside the dialog host) so the queue and settings draft survive closing. -->
      <WsModal v-if="modules.visits.has('temporary')" :open="route.name === 'temporary'" :escape="false" title="临时识别" subtitle="识别零散发票，结果只在本窗口，不写入任何公司档案。" :wide="true" @close="closeTemporary">
        <TemporaryRecognitionView :active="route.name === 'temporary'" :refresh="modules.refresh.temporary ?? 0" @exit="closeTemporary" />
      </WsModal>
      <template v-for="item in MODULES" :key="item.id">
        <WorkspaceModule v-if="modules.visits.has(item.id)" v-show="shown === item.id" :module="item.id" :path="item.path" :label="item.label" :active="shown === item.id" :recovery="recovery" @navigate="navigate" @appearance="appearance?.syncFromServer()" @state-changed="refreshData" @open-feedback="openFeedback" @open-server-connect="serverConnectOpen = true" @open-server-panel="openServerPanelFor" />
      </template>
      <TaxKnowledgeBase
        v-if="modules.visits.has('tax-kb')"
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
    <ServerConnectModal :open="serverConnectOpen" @close="serverConnectOpen = false" @connected="onServerConnected" />
    <WsModal v-if="workspace.createOpen" title="添加公司资料夹" subtitle="登记已有公司资料夹，或在空位置新建标准工作区。" @close="workspace.createOpen = false">
      <CompanyCreateForm @created="onCompanyCreated" @cancel="workspace.createOpen = false" />
    </WsModal>
    <WorkspaceSearchModal
      v-if="workspace.globalSearchOpen"
      @close="workspace.globalSearchOpen = false"
      @navigate-home="route.name !== 'home' && navigate('/')"
    />
    <Teleport to="body">
      <div
        v-if="autoMenuOpen"
        ref="autoMenuRef"
        class="rail-auto-menu"
        role="menu"
        aria-label="自动化子栏目菜单"
        :style="{ top: `${autoMenuPos.top}px`, left: `${autoMenuPos.left}px` }"
        @mouseenter="openAutoMenu(false)"
        @mouseleave="scheduleCloseAutoMenu"
        @keydown="onAutoMenuKeydown"
      >
        <div class="rail-auto-menu__head">自动化工作流</div>
        <button
          v-for="wf in AUTOMATION_WORKFLOWS"
          :key="wf.id"
          type="button"
          role="menuitem"
          class="rail-auto-menu__item"
          :class="{ 'is-active': shown === 'bookkeeping' && currentAutomationWorkflow === wf.id }"
          @click="selectAutomationFromMenu(wf.id)"
        >
          <WorkspaceIcon :name="wf.icon" />
          <div class="rail-auto-menu__text">
            <div class="rail-auto-menu__row">
              <strong>{{ wf.label }}</strong>
              <span v-if="wf.status !== 'ready'" class="tag">{{ wf.statusLabel }}</span>
            </div>
            <small>{{ wf.shortDesc }}</small>
          </div>
        </button>
      </div>
    </Teleport>
    <AgentApprovalModal />
    <AgentActivityModal @open-settings="agents.closeActivity(); navigate('/settings#agent')" />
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
