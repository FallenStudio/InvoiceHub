import { defineStore } from "pinia";
import { useCompaniesStore } from "./companies";
import { computed, reactive, ref, watch } from "vue";

// Home module of the workspace shell (WS-01): which objects are open as tabs, what is pinned in
// the sidebar, the sidebar width and the folder picked for a comparison. Tabs only exist here;
// other modules keep their own state. Pins, width and expanded companies are UI preferences of
// this browser profile (localStorage), never business data: losing them changes no amount.

export type TabKind = "company" | "directory" | "project" | "compare" | "new-company" | "tags" | "server-dir";

export interface WorkspaceTab {
  id: string;
  kind: TabKind;
  companyId?: string;
  dirKey?: string;
  project?: string;
  relation?: string;
  // Same-number check (WS-04): the second folder, possibly of another company.
  otherCompanyId?: string;
  otherDirKey?: string;
  // Read-only server directory view (WS-09 Option A).
  sourceId?: string;
  parentId?: string;
  sourceLabel?: string;
  dirLabel?: string;
  // Bumped by a double click on "hi.": the tab's view is rebuilt and reloads, other tabs keep theirs.
  refresh: number;
}

export interface WorkspaceReturnContext {
  companyId: string;
  generation: number;
  path: string;
  label: string;
  section?: string;
}

export interface CompareBase {
  companyId: string;
  dirKey: string;
}

export type InvoiceColumnKey =
  | "seller"
  | "buyer"
  | "format"
  | "invoice_number"
  | "project"
  | "classification"
  | "tax_rate"
  | "amount"
  | "invoice_date"
  | "status";

export const INVOICE_COLUMN_KEYS: readonly InvoiceColumnKey[] = [
  "seller",
  "buyer",
  "format",
  "invoice_number",
  "project",
  "classification",
  "tax_rate",
  "amount",
  "invoice_date",
  "status",
];
const INVOICE_COLUMN_SET = new Set<string>(INVOICE_COLUMN_KEYS);

export const SIDEBAR_DEFAULT = 292;
export const SIDEBAR_MIN = 220;
export const SIDEBAR_MAX = 460;
// The content area keeps at least this much room next to the sidebar.
export const CONTENT_MIN = 620;
const STORAGE_KEY = "invoicehub.workspace.v1";

interface Saved {
  pins?: unknown;
  sidebarWidth?: unknown;
  expanded?: unknown;
  hiddenInvoiceColumns?: unknown;
  stickyHScroll?: unknown;
}

function readSaved(): Saved {
  try {
    const value = JSON.parse(globalThis.localStorage?.getItem(STORAGE_KEY) ?? "{}");
    return value && typeof value === "object" ? (value as Saved) : {};
  } catch {
    return {};
  }
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}

function hiddenColumnsMap(value: unknown): Record<string, InvoiceColumnKey[]> {
  if (!value || typeof value !== "object" || Array.isArray(value)) return {};
  const result: Record<string, InvoiceColumnKey[]> = {};
  for (const [dirKey, raw] of Object.entries(value as Record<string, unknown>)) {
    if (!dirKey || !Array.isArray(raw)) continue;
    const cleaned = [...new Set(raw.filter((item): item is InvoiceColumnKey => typeof item === "string" && INVOICE_COLUMN_SET.has(item)))];
    if (cleaned.length) result[dirKey] = cleaned;
  }
  return result;
}

export function tabId(tab: Omit<WorkspaceTab, "id" | "refresh">): string {
  if (tab.kind === "server-dir") {
    return ["server-dir", tab.sourceId ?? "", tab.parentId ?? ""].join(":");
  }
  const parts = [tab.kind, tab.companyId ?? "", tab.dirKey ?? "", tab.project ?? "", tab.relation ?? ""];
  if (tab.otherCompanyId || tab.otherDirKey) parts.push(tab.otherCompanyId ?? "", tab.otherDirKey ?? "");
  return parts.join(":");
}

/** Width the sidebar may take in a window of `viewport` px next to a rail of `rail` px. */
export function clampSidebar(width: number, viewport: number, rail: number): { width: number; limited: "" | "min" | "max" } {
  const max = Math.max(SIDEBAR_MIN, Math.min(SIDEBAR_MAX, viewport - rail - CONTENT_MIN));
  if (width <= SIDEBAR_MIN) return { width: SIDEBAR_MIN, limited: "min" };
  if (width >= max) return { width: max, limited: "max" };
  return { width: Math.round(width), limited: "" };
}

export const useWorkspaceStore = defineStore("workspace", () => {
  const saved = readSaved();
  const companies = useCompaniesStore();
  type Group = { tabs: WorkspaceTab[]; activeId: string | null; seeded: boolean };
  const groups = reactive<Record<string, Group>>(Object.create(null));
  const globalOpen = ref(false);
  const groupKey = computed(() => globalOpen.value ? "__global__" : companies.selectedId ?? "__global__");
  function ensureGroup(key: string) {
    groups[key] ??= { tabs: [], activeId: null, seeded: false };
    return groups[key]!;
  }
  watch(groupKey, ensureGroup, { immediate: true, flush: "sync" });
  const group = computed(() => groups[groupKey.value]!);
  const tabs = computed(() => group.value.tabs);
  const allTabs = computed(() => Object.values(groups).flatMap(item => item.tabs));
  const activeId = computed({
    get: () => group.value.activeId,
    set: (id: string | null) => { group.value.activeId = id; },
  });
  const seeded = computed({
    get: () => group.value.seeded,
    set: (value: boolean) => { group.value.seeded = value; },
  });
  const pins = ref<string[]>(stringList(saved.pins));
  const expanded = ref<string[]>(stringList(saved.expanded));
  const sidebarWidth = ref(typeof saved.sidebarWidth === "number" ? saved.sidebarWidth : SIDEBAR_DEFAULT);
  // Per-directory-type hidden invoice columns (e.g. hiding 购买方 in 成本发票 without hiding it
  // in 开具发票). Pure UI preference stored in localStorage alongside pins/width.
  const hiddenInvoiceColumns = ref<Record<string, InvoiceColumnKey[]>>(hiddenColumnsMap(saved.hiddenInvoiceColumns));
  // Whether persistent bottom horizontal scrollbars dock for tall wide tables (local UI preference).
  const stickyHScroll = ref<boolean>(typeof saved.stickyHScroll === "boolean" ? saved.stickyHScroll : true);
  const compareBase = ref<CompareBase | null>(null);
  // Prototype openWizard(): adding a company folder is a dialog over the current view, not a tab.
  const createOpen = ref(false);
  // Global cross-directory / cross-company search modal (WS-11, Cmd/Ctrl+K).
  const globalSearchOpen = ref(false);
  const globalSearchSeed = ref("");
  // One-shot cue set when the user explicitly clears workspace tabs to return to the
  // Home Start screen (calendar + tasks), preventing App.vue from auto-reopening overview.
  const suppressNextAutoOpen = ref(false);
  // One-shot cue handed from global search to DirectoryInvoices so clicking a hit opens
  // the target directory tab and narrows immediately to that invoice or filename.
  const pendingLocate = ref<{ companyId: string; dirKey: string; query: string; token: number } | null>(null);
  let locateToken = 0;
  // One-shot cue handed from Settings > 公司配置总览 to CompanyPanel so clicking a company
  // jumps reliably to its Settings section even if that company tab was not mounted yet.
  const pendingCompanySection = ref<{ companyId: string; section: string; token: number } | null>(null);
  let companySectionToken = 0;
  // WS-21 / WS-22: in-memory return context isolated per company & contextGeneration.
  const returnContext = ref<WorkspaceReturnContext | null>(null);

  // Revoke one-shot intents even on A → B → A before the next Vue render.
  watch(() => companies.contextGeneration, () => {
    globalOpen.value = false;
    pendingLocate.value = pendingCompanySection.value = null;
    returnContext.value = null;
  }, { flush: "sync" });
  watch(activeId, () => { pendingLocate.value = pendingCompanySection.value = null; }, { flush: "sync" });

  function setReturnContext(ctx: Omit<WorkspaceReturnContext, "generation"> | null): void {
    if (!ctx) {
      returnContext.value = null;
      return;
    }
    returnContext.value = {
      ...ctx,
      generation: companies.contextGeneration,
    };
  }

  function consumeReturnContext(companyId?: string | null): WorkspaceReturnContext | null {
    const ctx = returnContext.value;
    if (!ctx) return null;
    if (ctx.generation !== companies.contextGeneration) {
      returnContext.value = null;
      return null;
    }
    if (companyId && ctx.companyId !== companyId) return null;
    returnContext.value = null;
    return ctx;
  }

  function openGlobalSearch(seed = ""): void {
    globalSearchSeed.value = seed;
    globalSearchOpen.value = true;
  }

  function locateInDirectory(companyId: string, dirKey: string, query: string): void {
    if (!open({ kind: "directory", companyId, dirKey })) return;
    pendingLocate.value = { companyId, dirKey, query: query.trim(), token: ++locateToken };
  }

  function consumeLocate(companyId: string, dirKey: string): string | null {
    const cue = pendingLocate.value;
    if (!cue || companies.selectedId !== companyId || cue.companyId !== companyId || cue.dirKey !== dirKey) return null;
    pendingLocate.value = null;
    return cue.query;
  }

  function openCompanySection(companyId: string, section: string): void {
    if (!open({ kind: "company", companyId })) return;
    pendingCompanySection.value = { companyId, section, token: ++companySectionToken };
  }

  function consumeCompanySection(companyId: string): string | null {
    const cue = pendingCompanySection.value;
    if (!cue || companies.selectedId !== companyId || cue.companyId !== companyId) return null;
    pendingCompanySection.value = null;
    return cue.section;
  }

  const active = computed(() => tabs.value.find((tab) => tab.id === activeId.value) ?? null);

  watch(
    [pins, expanded, sidebarWidth, hiddenInvoiceColumns, stickyHScroll],
    () => {
      try {
        globalThis.localStorage?.setItem(
          STORAGE_KEY,
          JSON.stringify({
            pins: pins.value,
            expanded: expanded.value,
            sidebarWidth: sidebarWidth.value,
            hiddenInvoiceColumns: hiddenInvoiceColumns.value,
            stickyHScroll: stickyHScroll.value,
          }),
        );
      } catch {
        // Private mode or a full quota: the preference just does not survive a reload.
      }
    },
    { deep: true },
  );

  function open(spec: Omit<WorkspaceTab, "id" | "refresh">): WorkspaceTab | null {
    if (spec.companyId && companies.selectedId !== spec.companyId && !companies.selectCompany(spec.companyId)) return null;
    globalOpen.value = !spec.companyId;
    const id = tabId(spec);
    let tab = tabs.value.find((item) => item.id === id);
    if (!tab) {
      tab = { ...spec, id, refresh: 0 };
      const index = tabs.value.findIndex((item) => item.id === activeId.value);
      tabs.value.splice(index < 0 ? tabs.value.length : index + 1, 0, tab);
    }
    activeId.value = id;
    seeded.value = true;
    return tab;
  }

  function close(id: string): void {
    for (const owner of Object.values(groups)) {
      const index = owner.tabs.findIndex(tab => tab.id === id);
      if (index < 0) continue;
      owner.tabs.splice(index, 1);
      if (owner.activeId === id) owner.activeId = (owner.tabs[index] ?? owner.tabs[index - 1])?.id ?? null;
      if (owner === groups.__global__ && !owner.tabs.length) globalOpen.value = false;
      return;
    }
  }

  /** Clear open tabs to return cleanly to the Home Start screen and return a restore snapshot for Undo. */
  function clearTabs(): {
    entries: { groupKey: string; tabs: WorkspaceTab[]; activeId: string | null }[];
    wasGlobal: boolean;
  } {
    const keys: string[] = [groupKey.value];
    if (globalOpen.value && companies.selectedId && !keys.includes(companies.selectedId)) {
      keys.push(companies.selectedId);
    }
    const entries: { groupKey: string; tabs: WorkspaceTab[]; activeId: string | null }[] = [];
    for (const key of keys) {
      const target = groups[key];
      if (!target || !target.tabs.length) continue;
      entries.push({
        groupKey: key,
        tabs: target.tabs.map((tab) => ({ ...tab })),
        activeId: target.activeId,
      });
      target.tabs.splice(0, target.tabs.length);
      target.activeId = null;
      target.seeded = true;
    }
    const wasGlobal = globalOpen.value;
    if (wasGlobal) globalOpen.value = false;
    return { entries, wasGlobal };
  }

  function restoreTabs(snapshot: {
    entries: { groupKey: string; tabs: WorkspaceTab[]; activeId: string | null }[];
    wasGlobal: boolean;
  }): void {
    if (!snapshot.entries.length) return;
    for (const entry of snapshot.entries) {
      const target = ensureGroup(entry.groupKey);
      target.tabs.splice(0, target.tabs.length, ...entry.tabs.map((tab) => ({ ...tab })));
      target.activeId = entry.activeId ?? entry.tabs[0]?.id ?? null;
      target.seeded = true;
    }
    if (snapshot.wasGlobal) globalOpen.value = true;
  }

  function closeCompany(companyId: string): void {
    for (const tab of allTabs.value.filter((item) => item.companyId === companyId || item.otherCompanyId === companyId)) close(tab.id);
    if (companies.selectedId === companyId) companies.clearSelection();
    delete groups[companyId];
    pins.value = pins.value.filter((pin) => pin.split(":")[1] !== companyId);
    if (compareBase.value?.companyId === companyId) compareBase.value = null;
  }

  function closeDirectory(companyId: string, dirKey: string): void {
    // Close the directory tab itself plus any same-number comparison tab referencing it;
    // sidebar pins use the `dir:` prefix while workspace tabs use `tabId({ kind: "directory", ... })`.
    for (const tab of allTabs.value.filter(
      (item) =>
        (item.companyId === companyId && item.dirKey === dirKey)
        || (item.otherCompanyId === companyId && item.otherDirKey === dirKey),
    )) {
      close(tab.id);
    }
    pins.value = pins.value.filter((pin) => pin !== `dir:${companyId}:${dirKey}`);
    if (compareBase.value?.companyId === companyId && compareBase.value.dirKey === dirKey) {
      compareBase.value = null;
    }
  }

  function refreshActive(): void {
    if (active.value) active.value.refresh += 1;
  }

  function togglePin(node: string): void {
    pins.value = pins.value.includes(node) ? pins.value.filter((pin) => pin !== node) : [...pins.value, node];
  }

  function toggleExpanded(companyId: string): void {
    expanded.value = expanded.value.includes(companyId)
      ? expanded.value.filter((id) => id !== companyId)
      : [...expanded.value, companyId];
  }

  function hiddenColumnsFor(dirKey: string, availableColumns: readonly InvoiceColumnKey[]): InvoiceColumnKey[] {
    const stored = (hiddenInvoiceColumns.value[dirKey] ?? []).filter((key) => availableColumns.includes(key));
    // Guard against corrupted/stale localStorage hiding every available column.
    if (availableColumns.length > 0 && stored.length >= availableColumns.length) return [];
    return stored;
  }

  function toggleInvoiceColumn(
    dirKey: string,
    column: InvoiceColumnKey,
    availableColumns: readonly InvoiceColumnKey[],
  ): boolean {
    if (!availableColumns.includes(column)) return false;
    const current = hiddenColumnsFor(dirKey, availableColumns);
    const nextMap = { ...hiddenInvoiceColumns.value };
    if (current.includes(column)) {
      const next = current.filter((item) => item !== column);
      if (next.length) nextMap[dirKey] = next;
      else delete nextMap[dirKey];
      hiddenInvoiceColumns.value = nextMap;
      return true;
    }
    // Never allow hiding the last remaining data column.
    if (availableColumns.length - current.length <= 1) return false;
    nextMap[dirKey] = [...current, column];
    hiddenInvoiceColumns.value = nextMap;
    return true;
  }

  function resetInvoiceColumns(dirKey: string): void {
    if (!hiddenInvoiceColumns.value[dirKey]?.length) return;
    const nextMap = { ...hiddenInvoiceColumns.value };
    delete nextMap[dirKey];
    hiddenInvoiceColumns.value = nextMap;
  }

  function resetAllInvoiceColumns(): void {
    if (!Object.keys(hiddenInvoiceColumns.value).length) return;
    hiddenInvoiceColumns.value = {};
  }

  function resetSidebarLayout(): void {
    sidebarWidth.value = SIDEBAR_DEFAULT;
    pins.value = [];
  }

  function setStickyHScroll(enabled: boolean): void {
    stickyHScroll.value = enabled;
  }

  return {
    groups, allTabs, globalOpen, tabs, activeId, active, pins, expanded, sidebarWidth, hiddenInvoiceColumns, stickyHScroll, compareBase, seeded, createOpen,
    globalSearchOpen, globalSearchSeed, pendingLocate, pendingCompanySection, suppressNextAutoOpen, returnContext,
    open, close, clearTabs, restoreTabs, closeCompany, closeDirectory, refreshActive, togglePin, toggleExpanded,
    openGlobalSearch, locateInDirectory, consumeLocate, openCompanySection, consumeCompanySection, setReturnContext, consumeReturnContext,
    hiddenColumnsFor, toggleInvoiceColumn, resetInvoiceColumns, resetAllInvoiceColumns, resetSidebarLayout, setStickyHScroll,
  };
});
