import type { InjectionKey, Ref } from "vue";

export const MODULES = [
  { id: "costs", path: "/costs", label: "成本分析", icon: "costs" },
  { id: "documents", path: "/documents", label: "单据", icon: "docs" },
  { id: "bookkeeping", path: "/bookkeeping", label: "做账", icon: "book" },
  { id: "ocr", path: "/ocr", label: "OCR", icon: "ocr" },
  { id: "consistency", path: "/consistency", label: "一致性", icon: "check" },
  { id: "settings", path: "/settings", label: "设置", icon: "gear" },
] as const;
export type ModuleId = typeof MODULES[number]["id"];

export type AutomationWorkflowId = "bookkeeping" | "invoicing" | "etax-readonly" | "tax";

export interface AutomationWorkflowMeta {
  id: AutomationWorkflowId;
  label: string;
  shortDesc: string;
  status: "ready" | "preview" | "planned";
  statusLabel: string;
  icon: string;
}

// Legacy workflow values remain valid for bookmarks and integrations.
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
];

export function parseAutomationWorkflow(raw: unknown): AutomationWorkflowId {
  const text = Array.isArray(raw) ? String(raw[0] ?? "") : String(raw ?? "");
  const normalized = text.trim().toLowerCase();
  const match = AUTOMATION_WORKFLOWS.find((item) => item.id === normalized);
  return match ? match.id : "bookkeeping";
}

export const PILLARS = [
  { id: "home", path: "/", label: "总览", icon: "home" },
  { id: "data", path: "/data", label: "资料", icon: "folder" },
  { id: "business", path: "/business", label: "经营", icon: "costs" },
  { id: "bookkeeping", path: "/bookkeeping", label: "做账", icon: "book" },
  { id: "review", path: "/review", label: "核对", icon: "check" },
] as const;

export const MENUS = {
  review: [
    ["monthly", "月度资料核对", "/review"],
    ["consistency", "异常与一致性", "/consistency"],
    ["payable", "收付款往来", "/review?view=payable"],
    ["deduction", "抵扣核对", "/review?view=deduction"],
    ["inventory", "进销存核对", "/review?view=inventory"],
    ["same_number", "跨目录同号检查", "/review?view=same_number"],
  ],
  bookkeeping: [
    ["voucher", "凭证草稿", "/bookkeeping"],
    ["stock", "库存核对", "/bookkeeping?view=stock"],
    ["salary", "工资社保", "/bookkeeping?view=salary"],
    ["tax", "税费记录", "/bookkeeping?workflow=tax"],
    ["mapping", "映射规则", "/bookkeeping?view=mapping"],
    ["setup", "账套设置", "/bookkeeping?view=setup"],
  ],
  business: [
    ["costs", "成本分析", "/costs"],
    ["projects", "项目汇总", "/business?view=projects"],
    ["invoicing", "开票草稿", "/bookkeeping?workflow=invoicing"],
    ["documents", "入库单与出库单", "/documents"],
  ],
} as const;

export function destination(name: string, query: Record<string, unknown>) {
  if (name === "review-monthly" || name === "review-monthly-detail") {
    return { pillar: "review" as const, view: "monthly" as const, label: "月度资料核对" as const };
  }
  const workflow = parseAutomationWorkflow(query.workflow);
  if (name === "bookkeeping" && query.workflow === "extensions") name = "home";
  if (name === "bookkeeping" && workflow !== "bookkeeping") name = workflow;
  for (const pillar of ["review", "bookkeeping", "business"] as const) {
    const menu = MENUS[pillar];
    const entry = name === pillar
      ? menu.find(([id]) => id === query.view) ?? menu[0]
      : menu.find(([id]) => id === name);
    if (entry) return { pillar, view: entry[0], label: entry[1] };
  }
  if (name === "etax-readonly") return { pillar: "tools", view: name, label: "电税只读核对" };
  if (name === "tax-kb") return { pillar: "tax-kb", view: name, label: "" };
  return { pillar: ["settings", "home", "data"].includes(name) ? name : "tools", view: name, label: "" };
}

export const VIEW_ACTIVE: InjectionKey<Readonly<Ref<boolean>>> = Symbol("workspace-view-active");
export const MODULE_CHANNEL = "invoicehub.workspace.v1";

export function moduleForPath(path: string) {
  return MODULES.find((item) => item.path === path);
}

const MONTHLY_REVIEW_PATH = /^\/review\/monthly(?:\/\d{4}-(?:0[1-9]|1[012])\/(?:input|output|bank|receipt|deduction|payroll|expense))?$/;

export function workspaceDestination(href: string): string | null {
  let url: URL;
  try { url = new URL(href, location.href); } catch { return null; }
  if (url.origin !== location.origin || url.username || url.password) return null;
  if (
    !PILLARS.some(item => item.path === url.pathname)
    && !MONTHLY_REVIEW_PATH.test(url.pathname)
    && !["/temporary", "/tax-kb"].includes(url.pathname)
    && !moduleForPath(url.pathname)
  ) return null;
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
