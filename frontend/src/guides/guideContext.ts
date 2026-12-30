import type { Company, CompanySubdir, FolderRole } from "../api/types";
import { destination } from "../modules";
import { SUBDIR_STATUS_LABELS } from "../format";
import { effectiveFolderRole } from "../relations";
import { FOLDER_ROLE_GUIDES, STANDARD_FOLDER_ROLES, type GuideModuleId } from "./guideRegistry";

export interface LiveFolderRouteItem {
  key: FolderRole;
  label: string;
  shortTag: string;
  file: string;
  formats: string;
  actionShort: string;
  resultShort: string;
  statusText: string;
  statusTone: "ok" | "warn" | "muted" | "remote";
  pathDisplay: string;
  canOpen: boolean;
}

/** Resolve the current workspace route into the matching GuideModuleId without side effects. */
export function resolveGuideModuleId(
  routeName: string,
  routeQuery: Record<string, unknown>,
  hasOpenTabs: boolean,
  activeTabSection?: string,
): GuideModuleId {
  if (routeName === "temporary") return "temporary";
  if (routeName === "tax-kb" || routeName === "ocr" || routeName === "etax-readonly") return "tools";
  if (routeName === "settings") return "settings";
  const dest = destination(routeName, routeQuery);
  if (dest.pillar === "business") return "business";
  if (dest.pillar === "bookkeeping") return "bookkeeping";
  if (dest.pillar === "review") return "review";
  if (dest.pillar === "tools" || dest.pillar === "tax-kb") return "tools";
  if (dest.pillar === "data") return "data";
  if (dest.pillar === "home") {
    if (!hasOpenTabs) return "home";
    if (activeTabSection === "directories" || activeTabSection === "ledger") return "data";
    return "overview";
  }
  return "overview";
}

/**
 * Pure read-only projection of the 6 standard folder routes from already-loaded company data.
 * Never triggers a directory scan or network request.
 */
export function buildLiveFolderRoutes(company: Company | null | undefined): LiveFolderRouteItem[] {
  const subdirs: CompanySubdir[] = company?.subdirs ?? [];
  const bound = new Set(company?.bound_source_roles ?? []);
  return STANDARD_FOLDER_ROLES.map((meta) => {
    const slot = subdirs.find((item) => item.key === meta.key && item.kind !== "custom")
      ?? subdirs.find((item) => item.key === meta.key);
    const isRemote = slot?.source_kind === "server_source" || bound.has(meta.key);
    if (!company) {
      return {
        key: meta.key,
        label: meta.label,
        shortTag: meta.shortTag,
        file: meta.file,
        formats: meta.formats,
        actionShort: meta.actionShort,
        resultShort: meta.resultShort,
        statusText: "标准目录示例",
        statusTone: "muted",
        pathDisplay: meta.label,
        canOpen: false,
      };
    }
    if (isRemote) {
      return {
        key: meta.key,
        label: meta.label,
        shortTag: meta.shortTag,
        file: meta.file,
        formats: meta.formats,
        actionShort: "查看服务器完整汇总",
        resultShort: meta.resultShort,
        statusText: "服务器只读",
        statusTone: "remote",
        pathDisplay: slot?.relative_path || meta.label,
        canOpen: false,
      };
    }
    if (!slot) {
      return {
        key: meta.key,
        label: meta.label,
        shortTag: meta.shortTag,
        file: meta.file,
        formats: meta.formats,
        actionShort: meta.actionShort,
        resultShort: meta.resultShort,
        statusText: "尚未配置",
        statusTone: "muted",
        pathDisplay: meta.label,
        canOpen: false,
      };
    }
    if (slot.hidden) {
      return {
        key: meta.key,
        label: meta.label,
        shortTag: meta.shortTag,
        file: meta.file,
        formats: meta.formats,
        actionShort: meta.actionShort,
        resultShort: meta.resultShort,
        statusText: "已隐藏",
        statusTone: "muted",
        pathDisplay: slot.relative_path || meta.label,
        canOpen: false,
      };
    }
    const present = slot.status === "present";
    return {
      key: meta.key,
      label: slot.label || meta.label,
      shortTag: meta.shortTag,
      file: meta.file,
      formats: meta.formats,
      actionShort: meta.actionShort,
      resultShort: meta.resultShort,
      statusText: present ? "已连接" : SUBDIR_STATUS_LABELS[slot.status] || "待核对",
      statusTone: present ? "ok" : "warn",
      pathDisplay: slot.relative_path || meta.label,
      canOpen: present,
    };
  });
}

/**
 * Checks whether the current screen holds an active modal, unsaved draft, or unknown-write lock.
 * When true, SpotlightTour stays on the current page and renders an inline schematic fallback
 * rather than risking navigation that could disrupt in-progress work.
 */
export function hasUnsafeGuideNavigationState(): boolean {
  if (typeof document === "undefined") return false;
  // Any open dialog outside the guide overlay itself blocks auto-navigation.
  const dialogs = document.querySelectorAll('.ws-modal:not(.guide-atlas-modal), [role="dialog"]:not(.guide-atlas-modal):not(.guide-spotlight-card)');
  for (const el of Array.from(dialogs)) {
    const style = window.getComputedStyle(el);
    if (style.display !== "none" && style.visibility !== "hidden") return true;
  }
  // Explicit dirty/pending-write markers on active business editors.
  if (document.querySelector('[data-guide-dirty="true"], [data-guide-busy="true"]')) return true;
  // Check if user is actively typing in an editor input inside the main workspace.
  const active = document.activeElement as HTMLElement | null;
  if (active && active.closest(".content") && (active.tagName === "INPUT" || active.tagName === "TEXTAREA" || active.isContentEditable)) {
    if ((active as HTMLInputElement).value?.trim()) return true;
  }
  return false;
}

/** Find a visible DOM element for a stable data-guide-anchor attribute. */
export function findVisibleGuideAnchor(anchor: string): HTMLElement | null {
  if (typeof document === "undefined" || !anchor) return null;
  const escaped = typeof CSS !== "undefined" && typeof CSS.escape === "function"
    ? CSS.escape(anchor)
    : anchor.replace(/["\\]/g, "\\$&");
  const candidates = Array.from(document.querySelectorAll<HTMLElement>(`[data-guide-anchor="${escaped}"]`));
  for (const el of candidates) {
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    const style = window.getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") continue;
    return el;
  }
  return null;
}

export function isFolderRoleRemote(company: Company | null | undefined, role: FolderRole): boolean {
  if (!company) return false;
  if (company.bound_source_roles?.includes(role)) return true;
  const slot = company.subdirs?.find((item) => effectiveFolderRole(item) === role && item.kind !== "custom");
  return slot?.source_kind === "server_source";
}

export function folderGuideMeta(role: FolderRole) {
  return FOLDER_ROLE_GUIDES[role] ?? FOLDER_ROLE_GUIDES.general;
}
