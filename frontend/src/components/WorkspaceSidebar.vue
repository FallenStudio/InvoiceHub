<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import WorkspaceIcon from "./WorkspaceIcon.vue";
import WsModal from "./WsModal.vue";
import ProjectRenameModal from "./ProjectRenameModal.vue";
import CompanyFolderCreateModal from "./CompanyFolderCreateModal.vue";
import CompanyFolderEditModal from "./CompanyFolderEditModal.vue";
import CompanyFolderDeleteModal from "./CompanyFolderDeleteModal.vue";
import CompanyDeleteModal from "./CompanyDeleteModal.vue";
import { MENUS, destination } from "../modules";
import { useAgentsStore } from "../stores/agents";
import { skinBypassRequested } from "../appearance";
import { ApiError, request } from "../api/client";
import type { Company, CompanySubdir, ProjectRenameResult, ProjectSummary, SubdirPlan, WorkspaceProjectIndexPayload } from "../api/types";
import { errorText, SUBDIR_STATUS_LABELS } from "../format";
import { INVOICE_DIRS, SAME_NUMBER, effectiveFolderRole, relationFor, visibleSubdirs } from "../relations";
import { companySourceKey, useCompaniesStore } from "../stores/companies";
import { useNotificationsStore } from "../stores/notifications";
import { useSystemStore } from "../stores/system";
import { SIDEBAR_DEFAULT, clampSidebar, useWorkspaceStore } from "../stores/workspace";
import { toast } from "../toast";
import { vTooltip } from "../tooltip";
import { useGuideTour } from "../composables/useGuideTour";
import { resolveGuideModuleId } from "../guides/guideContext";

// Workspace sidebar (WS-01): 置顶 and 公司 › 项目 / 目录. Clicking a node opens it as a home tab;
// right click, the row's ⋯ button or Shift+F10 opens the same menu (pin, pick for a comparison).
// Opening a directory never changes the monitored folder; that stays an explicit action.
const emit = defineEmits<{ opened: []; server: [] }>();
const companies = useCompaniesStore();
const notifications = useNotificationsStore();
const system = useSystemStore();
const workspace = useWorkspaceStore();
const route = useRoute();
const router = useRouter();
const agents = useAgentsStore();
const guide = useGuideTour();
function openGuideAtlas(): void {
  headerMenu.value = notifOpen.value = searchOpen.value = false;
  const modId = resolveGuideModuleId(String(route.name ?? "home"), route.query, workspace.tabs.length > 0);
  guide.openAtlas(modId);
  emit("opened");
}
const page = computed(() => destination(String(route.name), route.query));
const menuItems = computed(() => {
  const key = page.value.pillar;
  return key === "review" || key === "business" || key === "bookkeeping" ? MENUS[key] : [];
});
const current = computed(() => companies.selected);
const quick = computed(() => {
  const ids = new Set([...companies.favoriteCompanyIds, ...companies.recentCompanyIds, ...companies.companies.map(item => item.id)]);
  return [...ids].map(id => companies.companies.find(item => item.id === id)).filter((item): item is Company => !!item).slice(0, 5);
});
const switcher = ref<HTMLElement>();
const searchField = ref<HTMLInputElement>();
const cursor = ref(0);
function toggleSwitcher() {
  searchOpen.value = !searchOpen.value;
  search.value = "";
  cursor.value = 0;
  if (searchOpen.value) void nextTick(() => searchField.value?.focus());
}
function moveCursor(step: number) {
  const n = visibleCompanies.value.length;
  if (!n) return;
  cursor.value = (cursor.value + n + step) % n;
  switcher.value?.querySelectorAll(".company-option")[cursor.value]?.scrollIntoView?.({ block: "nearest" });
}
function go(path: string) {
  searchOpen.value = notifOpen.value = false;
  void router.push(path);
  emit("opened");
}
function choose(item?: Company) {
  if (!item || !companies.selectCompany(item.id)) return;
  workspace.globalOpen = false;
  searchOpen.value = false;
  if (["settings", "tools"].includes(page.value.pillar) || route.query.view === "global") go("/");
  emit("opened");
}
function section(id: string) {
  if (!current.value) return;
  workspace.openCompanySection(current.value.id, id);
  go(id === "overview" || id === "settings" ? "/" : "/data");
}
const sameOpen = ref(false);
const left = ref("");
const right = ref("");
const invoiceNodes = computed(() => Array.from(nodesById.value.values()).filter(node =>
  node.subdir?.status === "present" && INVOICE_DIRS.includes(effectiveFolderRole(node.subdir))));
function showSameNumber() {
  left.value = right.value = "";
  sameOpen.value = true;
}
function checkSameNumber() {
  const a = invoiceNodes.value.find(node => node.id === left.value && node.company.id === current.value?.id);
  const b = invoiceNodes.value.find(node => node.id === right.value);
  if (!a || !b || a === b) return;
  sameOpen.value = false;
  openHome({ kind: "compare", relation: SAME_NUMBER, companyId: a.company.id, dirKey: a.dirKey, otherCompanyId: b.company.id, otherDirKey: b.dirKey });
}
const searchOpen = ref(false);
const search = ref("");
const indexedProjects = ref<Record<string, string[]>>({});
let indexedProjectsRevision = -1;
let indexLoading = false;

async function ensureProjectIndex(): Promise<void> {
  const rev = companies.list?.revision ?? 0;
  if (indexLoading || (indexedProjectsRevision === rev && Object.keys(indexedProjects.value).length > 0)) return;
  indexLoading = true;
  try {
    const res = await request<WorkspaceProjectIndexPayload>("/api/v1/workspace/project-index");
    indexedProjects.value = res.projects ?? {};
    indexedProjectsRevision = res.revision ?? rev;
  } catch {
    // Non-fatal: sidebar still searches company names, subdirs and already-expanded projects.
  } finally {
    indexLoading = false;
  }
}

watch(searchOpen, (open) => {
  if (open) void ensureProjectIndex();
});
watch(search, (value) => {
  cursor.value = 0;
  if (value.trim()) void ensureProjectIndex();
});

function projectNamesFor(companyId: string): string[] {
  const loaded = projects.value[companyId]?.names;
  if (loaded) return loaded;
  return indexedProjects.value[companyId] ?? [];
}
function searchTokens(): string[] {
  return search.value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
}
function matchesTokens(text: string, tokens: string[]): boolean {
  if (!tokens.length) return true;
  const folded = text.toLocaleLowerCase();
  return tokens.every((tok) => folded.includes(tok));
}
function companySelfMatches(company: Company, tokens: string[]): boolean {
  return matchesTokens(`${company.name} ${company.root_path}`, tokens);
}
function filteredSubdirs(company: Company): CompanySubdir[] {
  const all = visibleSubdirs(company);
  const tokens = searchTokens();
  if (!tokens.length || companySelfMatches(company, tokens)) return all;
  return all.filter((dir) => matchesTokens(`${company.name} ${dir.label} ${dir.role_label ?? ""} ${dir.relative_path}`, tokens));
}
function filteredProjects(company: Company): string[] {
  const all = projectNamesFor(company.id);
  const tokens = searchTokens();
  if (!tokens.length || companySelfMatches(company, tokens)) return all;
  return all.filter((name) => matchesTokens(`${company.name} ${name}`, tokens));
}
function isCompanyExpanded(company: Company): boolean {
  if (workspace.expanded.includes(company.id)) return true;
  const tokens = searchTokens();
  if (!tokens.length) return false;
  return !companySelfMatches(company, tokens) && (filteredSubdirs(company).length > 0 || filteredProjects(company).length > 0);
}
const visibleCompanies = computed(() => companies.companies.filter((company) => {
  const tokens = searchTokens();
  if (!tokens.length) return true;
  return companySelfMatches(company, tokens) || filteredSubdirs(company).length > 0 || filteredProjects(company).length > 0;
}));
function nodeIcon(node: SidebarNode): string {
  return node.kind === "company" ? "building" : node.kind === "project" ? "project" : effectiveFolderRole(node.subdir, node.dirKey) === "bank_flow_dir" ? "bank" : "folder";
}
function isCurrent(companyId: string, kind: SidebarNode["kind"], dirKey?: string): boolean {
  const current = workspace.active;
  return current?.companyId === companyId && current.kind === kind && (kind !== "directory" || current.dirKey === dirKey);
}
function openHome(spec: Parameters<typeof workspace.open>[0]): void {
  workspace.open(spec);
  if (spec.kind === "tags") go("/?view=global");
  else if (spec.kind === "compare") go("/review?view=same_number");
  else go(spec.kind === "company" ? "/" : "/data");
}
function openTaxKb(): void {
  go("/tax-kb");
}
const classicHref = computed(() => skinBypassRequested(route.query.no_skin) ? "/?no_skin=1" : "/");

const KIND_TAGS: Record<string, string> = {
  cost_invoice_dir: "进项",
  issued_invoice_dir: "销项",
  bank_flow_dir: "流水",
  input_deduction_dir: "抵扣",
  payroll_social_dir: "工资",
  expense_reimbursement_dir: "报销",
  general: "资料",
};

interface SidebarNode {
  id: string;
  kind: "company" | "directory" | "project";
  company: Company;
  dirKey?: string;
  project?: string;
  label: string;
  sub: string;
  path: string;
  subdir?: CompanySubdir;
}

// Project names per company, read when the company is first expanded (the summary reads two
// projections, so it is not fetched for collapsed companies).
const projects = ref<Record<string, { names: string[]; error: string; loading: boolean; sourceKey: string }>>({});

function companyNode(company: Company): SidebarNode {
  const visible = visibleSubdirs(company);
  const present = visible.filter((item) => item.status === "present").length;
  return {
    id: `company:${company.id}`, kind: "company", company, label: company.name,
    sub: `${company.current_taxpayer_label} · 目录已连接 ${present}/${visible.length}`, path: company.root_path,
  };
}

function directoryNode(company: Company, subdir: CompanySubdir): SidebarNode {
  const roleTag = subdir.kind === "custom" ? ` · ${subdir.location === "external" ? "外部导入" : "自定义"} · ${subdir.role_label ?? ""}` : "";
  return {
    id: `dir:${company.id}:${subdir.key}`, kind: "directory", company, dirKey: subdir.key, subdir,
    label: subdir.label, sub: `${company.name}${roleTag}`, path: subdir.path,
  };
}

function projectNode(company: Company, name: string): SidebarNode {
  return { id: `project:${company.id}:${name}`, kind: "project", company, project: name, label: name, sub: company.name, path: company.root_path };
}

const nodesById = computed(() => {
  const map = new Map<string, SidebarNode>();
  for (const company of companies.companies) {
    const node = companyNode(company);
    map.set(node.id, node);
    for (const subdir of visibleSubdirs(company)) {
      const child = directoryNode(company, subdir);
      map.set(child.id, child);
    }
    for (const name of projects.value[company.id]?.names ?? []) {
      const child = projectNode(company, name);
      map.set(child.id, child);
    }
  }
  return map;
});

// A pin whose company was removed simply disappears; project pins survive until projects load.
const pinned = computed(() =>
  workspace.pins.map((id) => nodesById.value.get(id) ?? pinnedProject(id)).filter((node): node is SidebarNode => !!node),
);

function pinnedProject(id: string): SidebarNode | null {
  const [kind, companyId, ...rest] = id.split(":");
  const company = companies.companies.find((item) => item.id === companyId);
  return kind === "project" && company ? projectNode(company, rest.join(":")) : null;
}

const watchLabel = computed(() => {
  const company = companies.companies.find((item) => item.monitored);
  const subdir = company?.subdirs.find((item) => item.key === company.monitored_subdir_key);
  if (company && subdir) return `${company.name} · ${subdir.label}`;
  return system.settings?.watch_dir || "";
});

async function loadProjects(company: Company): Promise<void> {
  if (company.root_status !== "present") return;
  const sourceKey = companySourceKey(company, ["cost_invoice_dir", "issued_invoice_dir"]);
  projects.value[company.id] = { names: [], error: "", loading: true, sourceKey };
  try {
    const summary = await request<ProjectSummary>(`/api/v1/companies/${encodeURIComponent(company.id)}/projects?granularity=year`);
    if (projects.value[company.id]?.sourceKey !== sourceKey) return;
    projects.value[company.id] = { sourceKey, names: summary.projects.filter((row) => !row.unassigned).map((row) => row.project), error: "", loading: false };
  } catch (cause) {
    if (projects.value[company.id]?.sourceKey === sourceKey) projects.value[company.id] = { sourceKey, names: [], error: errorText(cause), loading: false };
  }
}

function toggle(company: Company): void {
  workspace.toggleExpanded(company.id);
  if (workspace.expanded.includes(company.id) && !projects.value[company.id]) void loadProjects(company);
}

// Companies remembered as expanded load their projects once the list is known.
watch(
  () => companies.companies,
  (list) => {
    for (const company of list) {
      const cached = projects.value[company.id];
      if (cached && cached.sourceKey !== companySourceKey(company, ["cost_invoice_dir", "issued_invoice_dir"])) delete projects.value[company.id];
      if (workspace.expanded.includes(company.id) && !projects.value[company.id]) void loadProjects(company);
    }
  },
  { immediate: true },
);

function open(node: SidebarNode): void {
  closeMenu(false);
  const spec = { kind: node.kind, companyId: node.company.id, dirKey: node.dirKey, project: node.project };
  if (node.kind === "company") {
    workspace.openCompanySection(node.company.id, "overview");
    go("/");
  } else openHome(spec);
}

// ---- comparison: pick one folder, then compare another folder with it. A related pair of one
// company is reconciled; two invoice folders otherwise (also across companies) only get the
// same-number check; anything else is refused with the reason.
function compareState(node: SidebarNode): { ok: boolean; reason: string; relation?: string } {
  const base = workspace.compareBase;
  if (!base || node.kind !== "directory") return { ok: false, reason: "" };
  const sameCompany = base.companyId === node.company.id;
  if (sameCompany && base.dirKey === node.dirKey) return { ok: false, reason: "这是已选的目录" };
  const relation = sameCompany ? relationFor(base.dirKey, node.dirKey ?? "") : null;
  if (relation) return { ok: true, reason: relation.label, relation: relation.id };
  const baseCompany = companies.companies.find((item) => item.id === base.companyId);
  const baseSubdir = baseCompany?.subdirs.find((item) => item.key === base.dirKey);
  const baseRole = effectiveFolderRole(baseSubdir, base.dirKey);
  const nodeRole = effectiveFolderRole(node.subdir, node.dirKey ?? "");
  if (INVOICE_DIRS.includes(baseRole) && INVOICE_DIRS.includes(nodeRole)) {
    return { ok: true, reason: "检查两个目录是否有相同发票号", relation: SAME_NUMBER };
  }
  return { ok: false, reason: sameCompany ? "这两类资料不能直接配对核对" : "不同公司之间只能核对发票目录的相同票号" };
}

function pickForCompare(node: SidebarNode): void {
  workspace.compareBase = node.dirKey ? { companyId: node.company.id, dirKey: node.dirKey } : null;
  closeMenu();
}

function compareWith(node: SidebarNode): void {
  const state = compareState(node);
  const base = workspace.compareBase;
  if (!state.ok || !base) return;
  if (state.relation === SAME_NUMBER) {
    openHome({ kind: "compare", companyId: base.companyId, dirKey: base.dirKey, relation: SAME_NUMBER,
      otherCompanyId: node.company.id, otherDirKey: node.dirKey });
  } else {
    go(state.relation === "receivable" ? "/review?view=payable&side=receivable" : "/review?view=" + state.relation);
  }
  workspace.compareBase = null;
  closeMenu(false);
  emit("opened");
}

function isBase(node: SidebarNode): boolean {
  return node.kind === "directory" && workspace.compareBase?.companyId === node.company.id && workspace.compareBase.dirKey === node.dirKey;
}

// ---- context menu
const menu = ref<{ node: SidebarNode; x: number; y: number; origin: HTMLElement | null } | null>(null);
const menuEl = ref<HTMLElement | null>(null);

// ---- custom & standard folder modals (create/import, edit/rename/role/promote, remove/trash)
const folderCreateModal = ref<{ company: Company; mode: "create" | "import" | "restore" } | null>(null);
const folderEditModal = ref<{ company: Company; subdir: CompanySubdir } | null>(null);
const folderDeleteModal = ref<{ company: Company; subdir: CompanySubdir } | null>(null);
const companyDeleteModal = ref<Company | null>(null);

function openCompanySettings(company: Company): void {
  closeMenu(false);
  workspace.openCompanySection(company.id, "settings");
  go("/");
}

async function openCompanyInExplorer(company: Company): Promise<void> {
  closeMenu(false);
  try {
    await companies.openCompanyRoot(company.id);
  } catch (cause) {
    toast(errorText(cause), "error", 4000);
  }
}

async function openSubdirInExplorer(node: SidebarNode): Promise<void> {
  if (!node.dirKey) return;
  closeMenu(false);
  try {
    await companies.openFolder(node.company.id, node.dirKey);
  } catch (cause) {
    toast(errorText(cause), "error", 4000);
  }
}

function openCompanyDelete(company: Company): void {
  closeMenu(false);
  companyDeleteModal.value = company;
}

function onCompanyDeleteDone(): void {
  companyDeleteModal.value = null;
}

function openFolderCreate(company: Company, mode: "create" | "import" | "restore" = "create"): void {
  closeMenu(false);
  folderCreateModal.value = { company, mode };
}

function openFolderEdit(node: SidebarNode): void {
  if (node.kind !== "directory" || !node.subdir) return;
  closeMenu(false);
  folderEditModal.value = { company: node.company, subdir: node.subdir };
}

function openFolderDelete(node: SidebarNode): void {
  if (node.kind !== "directory" || !node.subdir) return;
  closeMenu(false);
  folderDeleteModal.value = { company: node.company, subdir: node.subdir };
}

function onFolderCreateDone(folderId?: string): void {
  const companyId = folderCreateModal.value?.company.id;
  folderCreateModal.value = null;
  if (companyId && !workspace.expanded.includes(companyId)) workspace.toggleExpanded(companyId);
  if (companyId && folderId) openHome({ kind: "directory", companyId, dirKey: folderId });
}

function onFolderEditDone(nextKey?: string): void {
  const current = folderEditModal.value;
  folderEditModal.value = null;
  if (current && nextKey && nextKey !== current.subdir.key) {
    workspace.closeDirectory(current.company.id, current.subdir.key);
    openHome({ kind: "directory", companyId: current.company.id, dirKey: nextKey });
  }
}

function onFolderDeleteDone(result: { key: string; removedFromList: boolean; trashed: boolean }): void {
  const current = folderDeleteModal.value;
  folderDeleteModal.value = null;
  if (current && result.removedFromList) workspace.closeDirectory(current.company.id, result.key);
}

// ---- single missing subfolder creation (preview -> confirm -> mkdir only)
const createModal = ref<{ companyId: string; companyName: string; dirKey: string; label: string; plan: SubdirPlan | null; loading: boolean; busy: boolean; error: string } | null>(null);

async function startCreateSubdir(node: SidebarNode): Promise<void> {
  if (node.kind !== "directory" || !node.dirKey) return;
  closeMenu(false);
  const state = { companyId: node.company.id, companyName: node.company.name, dirKey: node.dirKey, label: node.label, plan: null as SubdirPlan | null, loading: true, busy: false, error: "" };
  createModal.value = state;
  try {
    const plan = await companies.subdirPlan(node.company.id, [node.dirKey]);
    if (createModal.value === state) createModal.value = { ...state, plan, loading: false };
  } catch (cause) {
    if (createModal.value === state) createModal.value = { ...state, loading: false, error: errorText(cause) };
  }
}

async function confirmCreateSubdir(): Promise<void> {
  const current = createModal.value;
  if (!current?.plan || current.busy) return;
  current.busy = true;
  current.error = "";
  try {
    const result = await companies.createSubdirs(current.companyId, current.plan.plan_hash, [current.dirKey]);
    if (result.failed.length) {
      current.error = result.failed.map((item) => item.message).join("；");
      current.busy = false;
      return;
    }
    createModal.value = null;
    window.dispatchEvent(new CustomEvent("workspace:company-refreshed", { detail: { companyId: current.companyId } }));
    toast(`已创建空文件夹「${current.label}」`);
  } catch (cause) {
    current.error = cause instanceof ApiError && cause.code === "COMPANY_PLAN_STALE" ? "目录状态已变化，请关闭后重新打开预览。" : errorText(cause);
    current.busy = false;
  }
}

function openMenu(node: SidebarNode, event: MouseEvent | KeyboardEvent): void {
  const origin = (event.currentTarget as HTMLElement | null) ?? null;
  const box = origin?.getBoundingClientRect();
  const fromPointer = event instanceof MouseEvent && event.clientX;
  const x = fromPointer ? (event as MouseEvent).clientX : (box?.right ?? 0) - 8;
  const y = fromPointer ? (event as MouseEvent).clientY : (box?.bottom ?? 0);
  menu.value = { node, x: Math.max(8, Math.min(x, window.innerWidth - 220)), y: Math.max(8, Math.min(y, window.innerHeight - 260)), origin };
  void nextTick(() => {
    const el = menuEl.value;
    if (el && menu.value) {
      const rect = el.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        menu.value = {
          ...menu.value,
          x: Math.max(8, Math.min(x, window.innerWidth - rect.width - 8)),
          y: Math.max(8, Math.min(y, window.innerHeight - rect.height - 8)),
        };
      }
      el.querySelector<HTMLElement>("button:not(:disabled)")?.focus();
    }
  });
}

function closeMenu(restoreFocus = true): void {
  const origin = menu.value?.origin;
  menu.value = null;
  if (restoreFocus) origin?.focus();
}

function onRowKey(node: SidebarNode, event: KeyboardEvent): void {
  if (event.key === "ContextMenu" || (event.shiftKey && event.key === "F10")) {
    event.preventDefault();
    openMenu(node, event);
  }
}

function onMenuKey(event: KeyboardEvent): void {
  const items = [...(menuEl.value?.querySelectorAll<HTMLElement>("button:not(:disabled)") ?? [])];
  const index = items.indexOf(document.activeElement as HTMLElement);
  if (event.key === "Escape") closeMenu();
  else if (event.key === "ArrowDown") items[(index + 1) % items.length]?.focus();
  else if (event.key === "ArrowUp") items[(index - 1 + items.length) % items.length]?.focus();
  else return;
  event.preventDefault();
}

function onDocumentPointer(event: PointerEvent): void {
  const target = event.target as Node | null;
  if (searchOpen.value && !switcher.value?.contains(target)) searchOpen.value = false;
  if (menu.value && !menuEl.value?.contains(target)) closeMenu(false);
  if (headerMenu.value && !sidebarHeadEl.value?.contains(target)) headerMenu.value = false;
  if (notifOpen.value && !sidebarHeadEl.value?.contains(target)) notifOpen.value = false;
}
function onDocumentKeydown(event: KeyboardEvent): void {
  if (event.key !== "Escape") return;
  if (notifOpen.value) notifOpen.value = false;
  if (headerMenu.value) headerMenu.value = false;
  if (searchOpen.value) searchOpen.value = false;
}
document.addEventListener("pointerdown", onDocumentPointer);
document.addEventListener("keydown", onDocumentKeydown);

// ---- hover card with the full name and path (long names are cut with an ellipsis)
const card = ref<{ node: SidebarNode; top: number; left: number } | null>(null);
let cardTimer: ReturnType<typeof setTimeout> | undefined;

function showCard(node: SidebarNode, event: Event): void {
  clearTimeout(cardTimer);
  const box = (event.currentTarget as HTMLElement).getBoundingClientRect();
  cardTimer = setTimeout(() => {
    card.value = { node, top: box.top, left: box.right + 8 };
  }, 450);
}

function hideCard(): void {
  clearTimeout(cardTimer);
  card.value = null;
}

// ---- resize: 220—460 px, the content keeps at least 620 px; double click resets.
const limitHint = ref("");
const RAIL = 72;

function setWidth(width: number): void {
  const next = clampSidebar(width, window.innerWidth, RAIL);
  workspace.sidebarWidth = next.width;
  limitHint.value = next.limited === "min" ? "已到最小宽度" : next.limited === "max" ? "已到最大宽度" : "";
}

function startResize(event: PointerEvent): void {
  const handle = event.currentTarget as HTMLElement;
  handle.setPointerCapture(event.pointerId);
  const startX = event.clientX;
  const startWidth = workspace.sidebarWidth;
  const move = (next: PointerEvent) => setWidth(startWidth + next.clientX - startX);
  const stop = () => {
    handle.removeEventListener("pointermove", move);
    handle.removeEventListener("pointerup", stop);
    handle.removeEventListener("pointercancel", stop);
    setTimeout(() => (limitHint.value = ""), 900);
  };
  handle.addEventListener("pointermove", move);
  handle.addEventListener("pointerup", stop);
  handle.addEventListener("pointercancel", stop);
}

function onResizeKey(event: KeyboardEvent): void {
  if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    event.preventDefault();
    setWidth(workspace.sidebarWidth + (event.key === "ArrowRight" ? 16 : -16));
  } else if (event.key === "Home") {
    setWidth(SIDEBAR_DEFAULT);
  }
}

const headerMenu = ref(false);
const notifOpen = ref(false);
const sidebarHeadEl = ref<HTMLElement | null>(null);
const bellAriaLabel = computed(() => agents.pendingApprovalCount ? `通知与状态 · ${notifications.unreadCount} 条未读 · ${agents.pendingApprovalCount} 条 Agent 待审批` :
  notifications.unreadCount > 0
    ? `通知与状态（${notifications.badgeText} 条未读）`
    : "通知与状态",
);
function toggleNotifMenu(): void {
  headerMenu.value = false;
  notifOpen.value = !notifOpen.value;
  if (notifOpen.value) void notifications.load();
}
const renameModal = ref<{
  company: Company;
  fromName: string;
  revision: number;
  projectNames: string[];
} | null>(null);

async function startRenameProject(node: SidebarNode): Promise<void> {
  if (!node.project) return;
  closeMenu(false);
  try {
    const summary = await request<ProjectSummary>(`/api/v1/companies/${encodeURIComponent(node.company.id)}/projects?granularity=year`);
    renameModal.value = {
      company: node.company,
      fromName: node.project,
      revision: summary.assignments_revision,
      projectNames: summary.project_names,
    };
  } catch (cause) {
    toast(errorText(cause), "error", 4000);
  }
}

function onSidebarProjectRenamed(result: ProjectRenameResult): void {
  const activeModal = renameModal.value;
  renameModal.value = null;
  if (!activeModal) return;
  const company = activeModal.company;
  // Keep open project tabs and pins synchronized with the renamed project name.
  const oldTabId = `project:${company.id}:${result.from_name}`;
  const newTabId = `project:${company.id}:${result.to_name}`;
  const existingNew = workspace.tabs.find((tab) => tab.id === newTabId);
  for (const tab of workspace.tabs) {
    if (tab.id === oldTabId) {
      if (existingNew) {
        workspace.close(oldTabId);
        workspace.activeId = newTabId;
      } else {
        tab.id = newTabId;
        tab.project = result.to_name;
        if (workspace.activeId === oldTabId) workspace.activeId = newTabId;
      }
      break;
    }
  }
  if (workspace.pins.includes(oldTabId)) {
    workspace.pins = workspace.pins
      .map((pin) => (pin === oldTabId ? newTabId : pin))
      .filter((pin, idx, list) => list.indexOf(pin) === idx);
  }
  void loadProjects(company);
  toast(`已将项目「${result.from_name}」重命名为「${result.to_name}」`);
  window.dispatchEvent(new CustomEvent("workspace:company-refreshed", { detail: { companyId: company.id } }));
}

function onWorkspaceCompanyRefreshed(event: Event): void {
  const detail = (event as CustomEvent).detail;
  for (const company of companies.companies) {
    if (detail?.companyId && detail.companyId !== company.id) continue;
    if (workspace.expanded.includes(company.id)) void loadProjects(company);
  }
}
window.addEventListener("workspace:company-refreshed", onWorkspaceCompanyRefreshed);

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", onDocumentPointer);
  document.removeEventListener("keydown", onDocumentKeydown);
  window.removeEventListener("workspace:company-refreshed", onWorkspaceCompanyRefreshed);
  clearTimeout(cardTimer);
});
</script>

<template>
  <aside class="ws-sidebar" aria-label="工作区">
    <div ref="sidebarHeadEl" class="ws-sidebar__head">
      <button type="button" class="ws-brand" v-tooltip="'工作区菜单'" :aria-expanded="headerMenu" aria-haspopup="menu" @click="notifOpen = false; headerMenu = !headerMenu">InvoiceHub <WorkspaceIcon name="chev" /></button>
      <button type="button" class="ws-head-button" v-tooltip="bellAriaLabel" :aria-label="bellAriaLabel" :aria-expanded="notifOpen" aria-haspopup="dialog" @click="toggleNotifMenu">
        <WorkspaceIcon name="bell" />
        <span
          v-if="notifications.unreadCount + agents.pendingApprovalCount > 0"
          class="ws-icon-badge"
          :class="{ 'ws-icon-badge--wide': notifications.unreadCount > 99 }"
          aria-hidden="true"
        >{{ agents.pendingApprovalCount ? Math.min(99, agents.pendingApprovalCount + notifications.unreadCount) : notifications.badgeText }}</span>
      </button>
      <button type="button" class="ws-head-button" aria-label="全系统功能导览" v-tooltip="'全系统功能导览 (?)'" @click="openGuideAtlas"><WorkspaceIcon name="guide" /></button>
      <button type="button" class="ws-head-button" aria-label="全局搜索发票 ⌘K" v-tooltip="'全局搜索发票 ⌘K'" @click="workspace.openGlobalSearch(); emit('opened')"><WorkspaceIcon name="search" /></button>
      <div v-if="headerMenu" class="ws-menu ws-menu--head" role="menu" @keydown.escape="headerMenu = false">
        <button type="button" role="menuitem" @click="headerMenu = false; companies.load()">刷新公司清单</button>
        <button type="button" role="menuitem" @click="headerMenu = false; openHome({ kind: 'tags' })">发票标签</button>
        <a role="menuitem" :href="classicHref">返回经典界面</a>
      </div>
      <div v-if="notifOpen" class="ws-menu ws-menu--head ws-notif-menu" role="dialog" aria-label="通知中心" @keydown.escape="notifOpen = false">
        <div class="ws-notif-menu__head">
          <strong>通知<span v-if="notifications.unreadCount > 0" class="muted"> · {{ notifications.badgeText }} 未读</span></strong>
          <div class="ws-notif-menu__actions">
            <button v-if="notifications.unreadCount > 0" type="button" class="link" @click="notifications.markRead()">全部已读</button>
            <button v-if="notifications.items.length > 0" type="button" class="link" @click="notifications.clearAll()">清空</button>
          </div>
        </div>
        <div class="ws-notif-menu__quick">
          <button v-if="agents.pendingApprovalCount" type="button" class="ws-notif-menu__action ws-notif-menu__action--warn" @click="notifOpen = false; agents.showApprovalsModal()">Agent 待审批 · {{ agents.pendingApprovalCount }}</button>
          <button type="button" class="ws-notif-menu__action" @click="notifOpen = false; agents.openActivity()">Agent 活动</button>
          <button type="button" class="ws-notif-menu__action" @click="go('/settings#agent')">Agent 与 MCP 设置</button>
        </div>
        <div v-if="notifications.items.length" class="ws-notif-list">
          <button
            v-for="item in notifications.items"
            :key="item.id"
            type="button"
            class="ws-notif-item"
            :class="{ 'ws-notif-item--unread': !item.read }"
            @click="!item.read && notifications.markRead([item.id])"
          >
            <span class="ws-notif-item__top">
              <span v-if="!item.read" class="ws-notif-item__dot" aria-hidden="true" />
              <strong>{{ item.title }}</strong>
              <span class="ws-notif-item__time">{{ item.created_at.slice(5, 16).replace("T", " ") }}</span>
            </span>
            <span v-if="item.message" class="ws-notif-item__msg">{{ item.message }}</span>
          </button>
        </div>
        <p v-else class="muted ws-notif-empty">暂无通知</p>
      </div>
    </div>
    <div class="ws-pinned-tools" data-guide-anchor="sidebar-pinned-tools">
      <button type="button" class="ws-add" aria-haspopup="dialog" @click="workspace.openGlobalSearch(search.trim()); emit('opened')"><WorkspaceIcon name="search" />全局搜索发票 <kbd class="ws-kbd">⌘K</kbd></button>
      <button type="button" class="ws-add" @click="emit('server')"><svg class="hub-icon" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="18" height="12" rx="2" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M12 15v4m-6 2h12M4 18h3m10 0h3" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>服务器链接（试验版）</button>
      <button type="button" class="ws-add" :class="{ 'ws-add--active': route.name === 'tax-kb' }" @click="openTaxKb"><WorkspaceIcon name="book" />税务知识库 · 办税日历</button>
    </div>
    <div class="company-switch" ref="switcher" @keydown.esc.stop="searchOpen = false">
      <button type="button" class="company-trigger" aria-haspopup="dialog" :aria-expanded="searchOpen" @click="toggleSwitcher">
        <span class="ws-label">{{ current?.name || "选择公司" }}</span>
        <span v-if="current?.current_taxpayer_label" class="tag">{{ current.current_taxpayer_label }}</span>
        <WorkspaceIcon name="chev" />
      </button>
      <div v-if="searchOpen" class="company-popover" role="dialog" aria-label="切换公司">
        <input ref="searchField" v-model="search" aria-label="搜索公司、项目或目录" placeholder="搜索公司、项目或目录"
          @keydown.down.prevent="moveCursor(1)" @keydown.up.prevent="moveCursor(-1)" @keydown.enter.prevent="choose(visibleCompanies[cursor])">
        <div class="company-options">
          <div v-for="(item,index) in visibleCompanies" :key="item.id" class="company-option" :class="{ highlighted: cursor === index }">
            <button type="button" @click="choose(item)" :title="item.name">{{ item.name }}</button>
            <button type="button" :aria-label="'常用公司 ' + item.name" :aria-pressed="companies.favoriteCompanyIds.includes(item.id)" @click="companies.toggleFavoriteCompany(item.id)">{{ companies.favoriteCompanyIds.includes(item.id) ? '★' : '☆' }}</button>
          </div>
          <p v-if="!visibleCompanies.length" class="muted">没有匹配的公司</p>
        </div>
        <button v-if="search.trim()" type="button" class="ws-search-global-jump" @click="searchOpen = false; workspace.openGlobalSearch(search.trim()); emit('opened')">跨公司搜索发票「{{ search.trim() }}」→</button>
        <button type="button" class="ws-add" @click="searchOpen = false; workspace.createOpen = true; emit('opened')">＋ 添加公司资料夹</button>
        <button type="button" :disabled="!current" @click="section('settings')">公司设置</button>
      </div>
    </div>
    <button v-if="agents.pendingApprovalCount" type="button" class="ws-add" @click="agents.showApprovalsModal()">Agent 待审批 · {{ agents.pendingApprovalCount }}</button>
    <p v-if="workspace.compareBase" class="ws-compare-hint" role="status">
      已选 {{ nodesById.get(`dir:${workspace.compareBase.companyId}:${workspace.compareBase.dirKey}`)?.label ?? "目录" }} 进行核对，请到另一个目录点“与已选项进行比较”（关联资料核对账目，其他发票目录检查重复票号）。
      <button type="button" class="link" @click="workspace.compareBase = null">取消</button>
    </p>

    <nav class="ws-tree" aria-label="公司与目录">
      <p v-if="companies.error" class="banner banner--error" role="alert">{{ companies.error }}</p>
      <template v-if="companies.companies.length > 1">
        <button type="button" class="ws-section favorites-toggle" :aria-expanded="!companies.favoritesCollapsed" @click="companies.favoritesCollapsed = !companies.favoritesCollapsed">常用公司 {{ companies.favoritesCollapsed ? '▸' : '▾' }}</button>
        <div v-if="!companies.favoritesCollapsed" class="favorites">
          <div v-for="item in quick" :key="item.id" class="ws-row ws-row--company">
            <button type="button" class="ws-node" :aria-label="item.name" :aria-pressed="current?.id === item.id" @click="choose(item)" @contextmenu.prevent="openMenu(companyNode(item), $event)" @keydown="onRowKey(companyNode(item), $event)">
              <WorkspaceIcon :name="companies.favoriteCompanyIds.includes(item.id) ? 'pin' : 'building'" /><span class="ws-label">{{ item.name }}</span>
            </button>
          </div>
        </div>
      </template>
      <div v-if="menuItems.length" class="pillar-menu">
        <button v-for="[id,label,path] in menuItems" :key="id" type="button" :aria-current="page.view === id ? 'page' : undefined"
          :disabled="!current && id === 'same_number'" @click="id === 'same_number' ? showSameNumber() : go(path)">{{ label }}</button>
      </div>
      <template v-else-if="current">
      <div class="pillar-menu" data-guide-anchor="sidebar-data">
        <button type="button" @click="section('overview')" :aria-current="page.view === 'home' && !workspace.globalOpen ? 'page' : undefined">公司总览</button>
        <button v-if="page.view !== 'data'" type="button" @click="section('directories')">全部资料</button>
        <template v-else>
          <button type="button" @click="section('ledger')">发票账簿</button>
          <button type="button" @click="section('projects')">项目</button>
        </template>
      </div>
      <template v-if="page.view !== 'data'">
      <h3 class="ws-section">置顶</h3>
      <p v-if="!pinned.length" class="ws-empty-pin">右键任意公司 / 项目 / 目录 →「置顶」</p>
      <template v-else>
        <ul>
          <li v-for="node in pinned" :key="`pin:${node.id}`" class="ws-row ws-row--pin" :class="{ 'ws-row--base': isBase(node) }">
            <button
              type="button"
              class="ws-node"
              :aria-label="`${node.label}（${node.sub}）`"
              @click="open(node)"
              @contextmenu.prevent="openMenu(node, $event)"
              @keydown="onRowKey(node, $event)"
              @mouseenter="showCard(node, $event)"
              @mouseleave="hideCard"
              @focus="hideCard"
            >
              <WorkspaceIcon :name="nodeIcon(node)" />
              <span class="ws-text"><span class="ws-label">{{ node.label }}</span><span class="ws-sub">{{ node.sub }}</span></span>
            </button>
            <button type="button" class="ws-more" v-tooltip="`${node.label} 的操作`" :aria-label="`${node.label} 的操作`" @click="openMenu(node, $event)">⋯</button>
          </li>
        </ul>
      </template>

      </template>
      <h3 class="ws-section">{{ page.view === 'data' ? '资料目录' : '常用目录' }}</h3>
      <ul>
        <li v-for="company in [current]" :key="company.id">
          <div class="ws-row ws-row--company">
            <button
              type="button"
              class="ws-toggle"
              v-tooltip="`${workspace.expanded.includes(company.id) ? '折叠' : '展开'} ${company.name}`"
              :aria-expanded="workspace.expanded.includes(company.id)"
              :aria-label="`展开 ${company.name}`"
              @click="toggle(company)"
            ><WorkspaceIcon name="chev" /></button>
            <button
              type="button"
              class="ws-node"
              :aria-label="`${company.name}（${companyNode(company).sub}）`"
              :aria-current="isCurrent(company.id, 'company') ? 'page' : undefined"
              @click="open(companyNode(company))"
              @contextmenu.prevent="openMenu(companyNode(company), $event)"
              @keydown="onRowKey(companyNode(company), $event)"
              @mouseenter="showCard(companyNode(company), $event)"
              @mouseleave="hideCard"
              @focus="hideCard"
            >
              <WorkspaceIcon name="building" />
              <span class="ws-text">
                <span class="ws-label">{{ company.name }}</span>
                <span class="ws-sub">{{ companyNode(company).sub }}<template v-if="company.root_status !== 'present'"> · 资料夹不可用</template></span>
              </span>
            </button>
            <button type="button" class="ws-more" v-tooltip="`${company.name} 的操作`" :aria-label="`${company.name} 的操作`" @click="openMenu(companyNode(company), $event)">⋯</button>
          </div>
          <ul class="ws-children">
            <template v-if="isCompanyExpanded(company)">
            <li v-if="projects[company.id]?.loading" class="muted ws-empty">读取项目…</li>
            <li v-else-if="projects[company.id]?.error" class="muted ws-empty" :title="projects[company.id]?.error">项目读取失败</li>
            <li v-for="name in filteredProjects(company)" :key="`p:${name}`" class="ws-row">
              <button
                type="button"
                class="ws-node"
                :aria-label="`项目 ${name}`"
                @click="open(projectNode(company, name))"
                @contextmenu.prevent="openMenu(projectNode(company, name), $event)"
                @keydown="onRowKey(projectNode(company, name), $event)"
                @mouseenter="showCard(projectNode(company, name), $event)"
                @mouseleave="hideCard"
                @focus="hideCard"
              >
                <WorkspaceIcon name="project" />
                <span class="ws-text"><span class="ws-label">{{ name }}</span></span>
              </button>
              <button type="button" class="ws-more" v-tooltip="`项目 ${name} 的操作`" :aria-label="`项目 ${name} 的操作`" @click="openMenu(projectNode(company, name), $event)">⋯</button>
            </li>
            </template>
            <li
              v-for="subdir in visibleSubdirs(company).slice(0, page.view === 'data' || isCompanyExpanded(company) ? undefined : 3)"
              :key="subdir.key"
              class="ws-row"
              :class="{ 'ws-row--missing': subdir.status !== 'present', 'ws-row--base': isBase(directoryNode(company, subdir)) }"
            >
              <button
                type="button"
                class="ws-node"
                :aria-label="`${subdir.label}${subdir.source_kind === 'server_source' ? '（服务器只读）' : subdir.status !== 'present' ? '（' + SUBDIR_STATUS_LABELS[subdir.status] + '）' : company.monitored_subdir_key === subdir.key ? '（当前监控目录）' : ''}`"
                :aria-current="isCurrent(company.id, 'directory', subdir.key) ? 'page' : undefined"
                @click="open(directoryNode(company, subdir))"
                @contextmenu.prevent="openMenu(directoryNode(company, subdir), $event)"
                @keydown="onRowKey(directoryNode(company, subdir), $event)"
                @mouseenter="showCard(directoryNode(company, subdir), $event)"
                @mouseleave="hideCard"
                @focus="hideCard"
              >
                <WorkspaceIcon :name="effectiveFolderRole(subdir) === 'bank_flow_dir' ? 'bank' : 'folder'" />
                <span class="ws-text"><span class="ws-label">{{ subdir.label }}</span></span>
                <span v-if="company.monitored_subdir_key === subdir.key && subdir.source_kind !== 'server_source'" class="ws-live" v-tooltip="'当前监控目录'" />
                <span class="ws-kind">{{ subdir.source_kind === "server_source" ? "只读" : subdir.status === "present" ? KIND_TAGS[effectiveFolderRole(subdir)] ?? "" : "缺失" }}</span>
              </button>
              <button
                v-if="compareState(directoryNode(company, subdir)).ok"
                type="button"
                class="ws-compare"
                v-tooltip="compareState(directoryNode(company, subdir)).reason"
                @click="compareWith(directoryNode(company, subdir))"
              >⇄ 比较</button>
              <button type="button" class="ws-more" v-tooltip="`${subdir.label} 的操作`" :aria-label="`${subdir.label} 的操作`" @click="openMenu(directoryNode(company, subdir), $event)">⋯</button>
            </li>
          </ul>
        </li>
      </ul>
      </template>
    </nav>
    <WsModal v-if="sameOpen" title="跨目录同号检查" @close="sameOpen = false">
      <div class="filters">
        <label class="field">本公司目录<select v-model="left"><option value="">请选择</option><option v-for="node in invoiceNodes.filter(n => n.company.id === current?.id)" :key="node.id" :value="node.id">{{ node.label }}</option></select></label>
        <label class="field">对照目录<select v-model="right"><option value="">请选择</option><option v-for="node in invoiceNodes" :key="node.id" :disabled="node.id === left" :value="node.id">{{ node.company.name }} · {{ node.label }}</option></select></label>
        <button type="button" class="primary" :disabled="!left || !right || left === right" @click="checkSameNumber">检查同号</button>
      </div>
    </WsModal>

    <p class="ws-status" :title="system.settings?.watch_dir || ''">
      <span class="ws-live" :class="{ 'ws-live--off': !watchLabel }" aria-hidden="true" />
      <span class="ws-status__text">{{ watchLabel ? `当前监控目录（仅 1 个）：${watchLabel}` : "未设置监控目录" }}</span>
    </p>

    <div
      class="ws-resize"
      role="separator"
      tabindex="0"
      aria-orientation="vertical"
      aria-label="调整侧栏宽度（左右方向键，Home 复位）"
      :aria-valuenow="workspace.sidebarWidth"
      aria-valuemin="220"
      aria-valuemax="460"
      @pointerdown="startResize"
      @dblclick="setWidth(SIDEBAR_DEFAULT)"
      @keydown="onResizeKey"
    >
      <span v-if="limitHint" class="ws-resize__hint" role="status">{{ limitHint }}</span>
    </div>

    <div v-if="card" class="ws-card" role="tooltip" :style="{ top: `${card.top}px`, left: `${card.left}px` }">
      <strong>{{ card.node.label }}</strong>
      <span v-if="card.node.sub" class="muted">{{ card.node.sub }}</span>
      <span class="path">{{ card.node.path }}</span>
    </div>

    <div
      v-if="menu"
      ref="menuEl"
      class="ws-menu"
      role="menu"
      :aria-label="`${menu.node.label} 的操作`"
      :style="{ left: `${menu.x}px`, top: `${menu.y}px` }"
      @keydown="onMenuKey"
    >
      <button type="button" role="menuitem" @click="open(menu.node)">在标签中打开</button>
      <button type="button" role="menuitem" @click="workspace.togglePin(menu.node.id); closeMenu()">
        {{ workspace.pins.includes(menu.node.id) ? "取消置顶" : "置顶" }}
      </button>
      <template v-if="menu.node.kind === 'company'">
        <button
          type="button"
          role="menuitem"
          @click="openFolderCreate(menu.node.company, 'create')"
        >新建 / 导入文件夹…</button>
        <button
          type="button"
          role="menuitem"
          @click="openCompanySettings(menu.node.company)"
        >编辑公司 / 重定位目录…</button>
        <button
          type="button"
          role="menuitem"
          :disabled="menu.node.company.root_status !== 'present'"
          @click="openCompanyInExplorer(menu.node.company)"
        >在文件管理器中打开</button>
        <button
          type="button"
          role="menuitem"
          class="ws-menu__danger"
          @click="openCompanyDelete(menu.node.company)"
        >移除或删除公司…</button>
      </template>
      <button
        v-if="menu.node.kind === 'project' && !menu.node.company.bound_source_roles?.length"
        type="button"
        role="menuitem"
        @click="startRenameProject(menu.node)"
      >重命名项目…</button>
      <template v-if="menu.node.kind === 'directory'">
        <button type="button" role="menuitem" @click="openFolderCreate(menu.node.company)">新建 / 导入文件夹…</button>
        <template v-if="menu.node.subdir?.source_kind !== 'server_source'">
          <button
            v-if="menu.node.subdir?.status === 'missing' && menu.node.subdir?.kind !== 'custom'"
            type="button"
            role="menuitem"
            @click="startCreateSubdir(menu.node)"
          >创建此文件夹…</button>
          <button
            type="button"
            role="menuitem"
            :disabled="menu.node.subdir?.status !== 'present'"
            @click="openSubdirInExplorer(menu.node)"
          >在文件管理器中打开</button>
          <button
            type="button"
            role="menuitem"
            @click="openFolderEdit(menu.node)"
          >重命名 / 功能指向…</button>
          <button
            type="button"
            role="menuitem"
            @click="openFolderDelete(menu.node)"
          >移除或移入回收站…</button>
        </template>
        <button
          v-if="!isBase(menu.node)"
          type="button"
          role="menuitem"
          :disabled="menu.node.subdir?.status !== 'present'"
          @click="pickForCompare(menu.node)"
        >选择以进行比较</button>
        <button v-else type="button" role="menuitem" @click="workspace.compareBase = null; closeMenu()">取消比较选择</button>
        <button
          v-if="workspace.compareBase && !isBase(menu.node)"
          type="button"
          role="menuitem"
          :disabled="!compareState(menu.node).ok"
          v-tooltip="compareState(menu.node).reason"
          @click="compareWith(menu.node)"
        >与已选项进行比较</button>
        <p v-if="workspace.compareBase && !isBase(menu.node) && !compareState(menu.node).ok" class="muted ws-menu__note">{{ compareState(menu.node).reason }}</p>
      </template>
    </div>

    <WsModal
      v-if="createModal"
      :title="`创建缺失文件夹 · ${createModal.label}`"
      :subtitle="`${createModal.companyName} · 只新建空文件夹，不会移动、删除或改写任何已有文件。`"
      @close="!createModal.busy && (createModal = null)"
    >
      <p v-if="createModal.loading" class="muted" aria-busy="true">正在核对目录路径…</p>
      <p v-if="createModal.error" class="banner banner--error" role="alert">{{ createModal.error }}</p>
      <template v-if="createModal.plan">
        <div class="overview-table-wrap"><table class="grid">
          <thead><tr><th>类型</th><th>子目录路径</th><th>处理</th></tr></thead>
          <tbody>
            <tr v-for="item in createModal.plan.items" :key="item.key" :class="{ 'row--danger': item.action === 'blocked' }">
              <td>{{ item.label }}</td>
              <td class="path mono">{{ item.relative_path }}</td>
              <td>{{ { create: "新建空文件夹", exists: "已存在，跳过", blocked: "无法创建" }[item.action] }}<span v-if="item.reason" class="muted">：{{ item.reason }}</span></td>
            </tr>
          </tbody>
        </table></div>
        <div class="actions">
          <button type="button" class="primary" :disabled="createModal.busy || !createModal.plan.create_count" :aria-busy="createModal.busy" @click="confirmCreateSubdir">{{ createModal.busy ? "创建中…" : "确认创建" }}</button>
          <button type="button" class="ghost" :disabled="createModal.busy" @click="createModal = null">取消</button>
        </div>
      </template>
    </WsModal>

    <ProjectRenameModal
      v-if="renameModal"
      :company-id="renameModal.company.id"
      :company-name="renameModal.company.name"
      :from-name="renameModal.fromName"
      :revision="renameModal.revision"
      :project-names="renameModal.projectNames"
      @close="renameModal = null"
      @done="onSidebarProjectRenamed"
    />

    <CompanyFolderCreateModal
      v-if="folderCreateModal"
      :company="folderCreateModal.company"
      :initial-mode="folderCreateModal.mode"
      @close="folderCreateModal = null"
      @done="onFolderCreateDone"
    />

    <CompanyFolderEditModal
      v-if="folderEditModal"
      :company="folderEditModal.company"
      :subdir="folderEditModal.subdir"
      @close="folderEditModal = null"
      @done="onFolderEditDone"
    />

    <CompanyFolderDeleteModal
      v-if="folderDeleteModal"
      :company="folderDeleteModal.company"
      :subdir="folderDeleteModal.subdir"
      @close="folderDeleteModal = null"
      @done="onFolderDeleteDone"
    />

    <CompanyDeleteModal
      v-if="companyDeleteModal"
      :company="companyDeleteModal"
      @close="companyDeleteModal = null"
      @done="onCompanyDeleteDone"
    />
  </aside>
</template>
