import type { InjectionKey, Ref } from "vue";

export const MODULES = [
  { id: "costs", path: "/costs", label: "成本分析", icon: "costs" },
  { id: "documents", path: "/documents", label: "单据", icon: "docs" },
  { id: "bookkeeping", path: "/bookkeeping", label: "自动化", icon: "auto" },
  { id: "ocr", path: "/ocr", label: "OCR", icon: "ocr" },
  { id: "consistency", path: "/consistency", label: "一致性", icon: "check" },
  { id: "settings", path: "/settings", label: "设置", icon: "gear" },
] as const;
export type ModuleId = typeof MODULES[number]["id"];

export type AutomationWorkflowId = "bookkeeping" | "invoicing" | "etax-readonly" | "tax" | "extensions";

export interface AutomationWorkflowMeta {
  id: AutomationWorkflowId;
  label: string;
  shortDesc: string;
  status: "ready" | "preview" | "planned";
  statusLabel: string;
  icon: string;
}

// Declarative Automation sub-workflow registry (AUTO-01).
// Keeps /bookkeeping and ModuleId="bookkeeping" 100% backward-compatible while
// exposing structured sub-columns under the upgraded "自动化" navigation entry.
export const AUTOMATION_WORKFLOWS: ReadonlyArray<AutomationWorkflowMeta> = [
  {
    id: "bookkeeping",
    label: "凭证生成",
    shortDesc: "凭证草稿、库存核对、工资社保、映射规则与账套设置",
    status: "ready",
    statusLabel: "可用",
    icon: "book",
  },
  {
    id: "invoicing",
    label: "自动化开票",
    shortDesc: "成本开票预估转官方双模板与受控草稿（永不自动开具）",
    status: "preview",
    statusLabel: "模板已就绪",
    icon: "docs",
  },
  {
    id: "etax-readonly",
    label: "电税只读取数与对账",
    shortDesc: "本地电税只读暂存、申报前逐栏分差与确认回写（永不自动申报）",
    status: "preview",
    statusLabel: "本地核对已就绪",
    icon: "check",
  },
  {
    id: "tax",
    label: "税务测算与政策知识库",
    shortDesc: "月度办税日历、免登录官方三源法规、12366 问答与税费记录",
    status: "ready",
    statusLabel: "可用",
    icon: "cal",
  },
  {
    id: "extensions",
    label: "可扩展自动化槽位",
    shortDesc: "银行流水辅助导入、进项勾选核对与月度结转引导预留位",
    status: "planned",
    statusLabel: "规划中",
    icon: "plus",
  },
];

export function parseAutomationWorkflow(raw: unknown): AutomationWorkflowId {
  const text = Array.isArray(raw) ? String(raw[0] ?? "") : String(raw ?? "");
  const normalized = text.trim().toLowerCase();
  const match = AUTOMATION_WORKFLOWS.find((item) => item.id === normalized);
  return match ? match.id : "bookkeeping";
}

export const VIEW_ACTIVE: InjectionKey<Readonly<Ref<boolean>>> = Symbol("workspace-view-active");
export const MODULE_CHANNEL = "invoicehub.workspace.v1";

export function moduleForPath(path: string) {
  return MODULES.find((item) => item.path === path);
}

export function workspaceDestination(href: string): string | null {
  let url: URL;
  try { url = new URL(href, location.href); } catch { return null; }
  if (url.origin !== location.origin || url.username || url.password) return null;
  if (url.pathname !== "/" && url.pathname !== "/tax-kb" && !moduleForPath(url.pathname)) return null;
  url.searchParams.delete("workspace_embed");
  url.searchParams.delete("workspace_view");
  return `${url.pathname}${url.search}${url.hash}`;
}

export function frameLocation(path: string, recovery: boolean): string {
  const url = new URL(path, location.href);
  const allowed = moduleForPath(url.pathname) || url.pathname === "/skins" || /^\/invoices\/[^/]+$/.test(url.pathname);
  if (url.origin !== location.origin || url.username || url.password || !allowed) throw new Error("模块页面地址无效");
  url.searchParams.set("workspace_embed", "1");
  if (recovery) url.searchParams.set("no_skin", "1");
  return `${url.pathname}${url.search}${url.hash}`;
}
