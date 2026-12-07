import type { BridgeStatusPayload, PreferencesData, Skin } from "./api/types";

export interface InvoiceHubMacBridge {
  backendOwnership?: string;
  canManageBackend?: boolean;
  pickWatchDir?: () => Promise<{ selected?: boolean; watch_dir?: string; validation?: Record<string, unknown> }>;
  pickOutboundDir?: () => Promise<{ selected?: boolean; outbound_invoice_dir?: string; validation?: Record<string, unknown> }>;
  pickOcrCandidateDir?: () => Promise<{ selected?: boolean; path?: string }>;
  installUpdate?: () => Promise<unknown>;
}

export function macBridge(): InvoiceHubMacBridge | undefined {
  return (window as unknown as { invoiceHubMac?: InvoiceHubMacBridge }).invoiceHubMac;
}

export function isBackendExternallyManaged(): boolean {
  const bridge = macBridge();
  return Boolean(bridge && (bridge.backendOwnership === "externalCompatible" || bridge.canManageBackend !== true));
}

export type SettingsSectionId =
  | "overview"
  | "appearance"
  | "preferences"
  | "paths"
  | "tags"
  | "documents"
  | "temporary"
  | "companies"
  | "ocr"
  | "sources"
  | "tax-kb"
  | "runtime"
  | "diagnostics"
  | "about";

export interface SettingsSectionMeta {
  id: SettingsSectionId;
  label: string;
  group: "general" | "business" | "connect" | "system";
}

export interface SettingsGroupMeta {
  id: "general" | "business" | "connect" | "system";
  label: string;
  items: ReadonlyArray<SettingsSectionMeta>;
}

export const SETTINGS_GROUPS: ReadonlyArray<SettingsGroupMeta> = [
  {
    id: "general",
    label: "常规与界面",
    items: [
      { id: "overview", label: "概览", group: "general" },
      { id: "appearance", label: "外观与图标", group: "general" },
      { id: "preferences", label: "界面与偏好", group: "general" },
    ],
  },
  {
    id: "business",
    label: "业务与数据",
    items: [
      { id: "paths", label: "发票目录", group: "business" },
      { id: "tags", label: "标签管理", group: "business" },
      { id: "documents", label: "单据设置", group: "business" },
      { id: "temporary", label: "临时识别", group: "business" },
      { id: "companies", label: "公司配置总览", group: "business" },
    ],
  },
  {
    id: "connect",
    label: "连接与识别",
    items: [
      { id: "ocr", label: "OCR 识别", group: "connect" },
      { id: "sources", label: "服务器与缓存", group: "connect" },
      { id: "tax-kb", label: "税务知识库", group: "connect" },
    ],
  },
  {
    id: "system",
    label: "系统与关于",
    items: [
      { id: "runtime", label: "运行与监控", group: "system" },
      { id: "diagnostics", label: "诊断与支持", group: "system" },
      { id: "about", label: "关于与更新", group: "system" },
    ],
  },
];

export const SETTINGS_SECTIONS: ReadonlyArray<SettingsSectionMeta> = SETTINGS_GROUPS.flatMap((group) => group.items);

export const INVOICE_COLUMN_LABELS: Record<string, string> = {
  seller: "销售方",
  buyer: "购买方",
  format: "格式",
  invoice_number: "发票号码",
  project: "项目",
  classification: "发票分类与业务",
  tax_rate: "税率",
  amount: "开票金额",
  invoice_date: "开票时间",
  status: "状态",
};

export const DIR_KEY_LABELS: Record<string, string> = {
  cost_invoice_dir: "成本发票",
  issued_invoice_dir: "开具发票",
  bank_statement_dir: "银行流水",
  payroll_dir: "工资社保",
  vouchers_dir: "凭证与账套",
  other_dir: "其他资料",
};

export function pathDisplayName(raw: string | undefined): string {
  const cleaned = String(raw || "").trim().replace(/[\\/]+$/, "");
  if (!cleaned) return "尚未设置";
  const parts = cleaned.split(/[\\/]/).filter(Boolean);
  return parts[parts.length - 1] ?? cleaned;
}

export function triggerLabelZh(value: string | undefined): string {
  const raw = String(value || "").trim().toLowerCase();
  if (!raw) return "暂无记录";
  const labels: Record<string, string> = {
    startup_sync: "启动时同步",
    event_sync: "文件变动自动同步",
    periodic_sync: "定时巡检同步",
    manual_rebuild: "手动重新汇总",
    manual_edit_detected: "检测到手工修改",
    manual_edit_auto_sync: "手工修改后自动同步",
  };
  return labels[raw] || value || "暂无记录";
}

export function parseSettingsSection(hash: string | undefined): SettingsSectionId {
  const normalized = String(hash || "").replace(/^#/, "").trim().toLowerCase();
  const match = SETTINGS_SECTIONS.find((item) => item.id === normalized);
  return match ? match.id : "overview";
}

export const DEFAULT_SETTINGS_PREFERENCES: PreferencesData = {
  cost_row_limit: 30,
  long_path_display: "truncate-hover-scroll",
  document_export_existing_strategy: "prompt",
  system_shutdown_behavior: "ask",
  startup_surface: "browser",
  auto_check_updates: true,
  allow_print_popups: true,
  ocr_candidate_dir: "",
};

export function normalizeSettingsPreferences(raw?: Partial<PreferencesData> | null): PreferencesData {
  const source = raw ?? {};
  const rowLimit = Number(source.cost_row_limit);
  const longPath = String(source.long_path_display || "").trim();
  const docStrategy = String(source.document_export_existing_strategy || "").trim();
  const shutdown = String(source.system_shutdown_behavior || "").trim();
  const surface = String(source.startup_surface || "").trim();
  return {
    cost_row_limit: [30, 60, 100].includes(rowLimit) ? rowLimit : DEFAULT_SETTINGS_PREFERENCES.cost_row_limit,
    long_path_display: longPath === "wrap" ? "wrap" : "truncate-hover-scroll",
    document_export_existing_strategy: docStrategy === "copy" || docStrategy === "open" ? docStrategy : "prompt",
    system_shutdown_behavior: shutdown === "keep_monitor" || shutdown === "stop_monitor" ? shutdown : "ask",
    startup_surface: surface === "desktop" ? "desktop" : "browser",
    auto_check_updates: typeof source.auto_check_updates === "boolean" ? source.auto_check_updates : true,
    allow_print_popups: typeof source.allow_print_popups === "boolean" ? source.allow_print_popups : true,
    ocr_candidate_dir: String(source.ocr_candidate_dir || "").trim(),
  };
}

export function shutdownBehaviorLabel(value: string | undefined): string {
  if (value === "keep_monitor") return "保留监控，仅关闭 WebUI";
  if (value === "stop_monitor") return "关闭 WebUI，并停止监控";
  return "每次询问";
}

export function monitorLabel(bridge?: BridgeStatusPayload | null): string {
  if (!bridge) return "读取失败";
  if (bridge.running && bridge.ready === false) return "启动中";
  if (bridge.running && bridge.observer_active === false) return "运行中（周期兜底）";
  if (bridge.running) return "运行中";
  if (bridge.reason === "stale_lock") return "锁文件残留";
  return "未运行";
}

export function monitorTone(bridge?: BridgeStatusPayload | null): "ok" | "warn" | "muted" {
  if (bridge?.running && bridge.ready === false) return "warn";
  if (bridge?.running && bridge.observer_active === false) return "warn";
  if (bridge?.running) return "ok";
  if (bridge?.reason === "stale_lock") return "warn";
  return "muted";
}

export function triggerLabel(value: string | undefined): string {
  const raw = String(value || "").trim();
  if (!raw) return "--";
  const aliases: Record<string, string> = {
    startup_sync: "STARTUP_SYNC",
    event_sync: "EVENT_SYNC",
    periodic_sync: "PERIODIC_SYNC",
    manual_rebuild: "MANUAL_REBUILD",
    manual_edit_detected: "MANUAL_EDIT_DETECTED",
    manual_edit_auto_sync: "MANUAL_EDIT_AUTO_SYNC",
  };
  return aliases[raw.toLowerCase()] || raw.toUpperCase();
}

export function joinDisplayPath(base: string | undefined, child: string): string {
  const text = String(base || "").trim();
  if (!text) return "--";
  const sep = text.includes("/") && !text.includes("\\") ? "/" : "\\";
  return `${text.replace(/[\\/]+$/, "")}${sep}${child}`;
}

export function formatBytes(value: unknown): string {
  const bytes = Number(value);
  if (!Number.isFinite(bytes) || bytes <= 0) return "--";
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${bytes} B`;
}

export function skinSwatches(skin: Skin): string[] {
  if (skin.id === "website-dark") return ["#242520", "#d9fb5c", "#f3f4ee", "#9cdeb4"];
  if (skin.id === "animal-island") return ["#fff3c5", "#2f9d83", "#72c6dd", "#f08b7f"];
  if (skin.id === "ink-pulse") return ["#11131d", "#d9ff37", "#7c4dff", "#ff4fa3"];
  return ["#111827", "#1f6feb", "#0f766e", "#ffffff"];
}

export async function copyTextToClipboard(text: string): Promise<void> {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "readonly");
  area.style.position = "fixed";
  area.style.left = "-9999px";
  document.body.appendChild(area);
  area.select();
  const ok = document.execCommand("copy");
  area.remove();
  if (!ok) throw new Error("无法写入剪贴板");
}
