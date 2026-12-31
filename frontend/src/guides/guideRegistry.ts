import type { FolderRole } from "../api/types";

export type GuideModuleId =
  | "overview"
  | "data"
  | "business"
  | "bookkeeping"
  | "review"
  | "home"
  | "temporary"
  | "tools"
  | "settings";

export interface GuideHotspot {
  id: string;
  /** ViewBox coordinate in 400x220 schematic stage */
  x: number;
  y: number;
  label: string;
  /** Concise single-line explanation (<= 28 Chinese chars) */
  tip: string;
  anchor?: string;
}

export interface GuideTourStep {
  id: string;
  moduleId: GuideModuleId;
  moduleLabel: string;
  title: string;
  tip: string;
  /** Stable DOM anchor looked up via [data-guide-anchor="..."] inside active visible view */
  anchor: string;
  /** Route path to navigate to only when cross-module navigation is verified safe */
  routePath: string;
  /** Optional company section when routePath is / or /data */
  companySection?: "overview" | "directories" | "ledger" | "projects";
  /** True when the step requires a selected company */
  requiresCompany?: boolean;
  /** True when local-only actions are shown; remote-bound companies see schematic fallback */
  requiresLocal?: boolean;
  /** Matching hotspot id inside GuideDiagram when DOM anchor is unavailable or degraded */
  diagramHotspotId: string;
}

export interface GuideModuleDef {
  id: GuideModuleId;
  label: string;
  shortLabel: string;
  group: "core" | "support";
  /** Marks the 4 daily pillars prioritized by accountants & owners */
  dailyPrimary?: boolean;
  tagline: string;
  /** Three concise tokens: input -> action -> output */
  flow: readonly [string, string, string];
  routePath: string;
  companySection?: "overview" | "directories";
  subItems: ReadonlyArray<string>;
  hotspots: ReadonlyArray<GuideHotspot>;
  tourSteps: ReadonlyArray<GuideTourStep>;
}

export interface FolderRoleGuideMeta {
  key: FolderRole;
  label: string;
  shortTag: string;
  file: string;
  formats: string;
  actionShort: string;
  how: string;
  resultShort: string;
  result: string;
  customResult: string;
}

const INVOICE_STEP =
  "放入发票原件（PDF、OFD 或 XML）。按提示「读取数据」，新增文件后可点「更新 → 增量更新」。在「发票列表」点「待核对」对照原票。";

export const FOLDER_ROLE_GUIDES: Record<FolderRole, FolderRoleGuideMeta> = {
  cost_invoice_dir: {
    key: "cost_invoice_dir",
    label: "成本发票",
    shortTag: "进项",
    file: "供应商开给本公司的采购发票",
    formats: "PDF · OFD · XML",
    actionShort: "读取数据 / 增量更新",
    how: INVOICE_STEP,
    resultShort: "进项账簿 · 成本分析",
    result: "在「资料 → 发票账簿」看进项，按开票日期归月。勾选清单另放到进项抵扣。",
    customResult: "本目录独立查看，文件不会自动并入公司的进销项票面。",
  },
  issued_invoice_dir: {
    key: "issued_invoice_dir",
    label: "开具发票",
    shortTag: "销项",
    file: "本公司开给客户的发票",
    formats: "PDF · OFD · XML",
    actionShort: "读取数据 / 增量更新",
    how: INVOICE_STEP,
    resultShort: "销项账簿 · 已开核销",
    result: "在「资料 → 发票账簿」看销项。销售方应为本公司，开票草稿不能替代原票。",
    customResult: "本目录独立查看，文件不会自动并入公司的进销项票面。",
  },
  expense_reimbursement_dir: {
    key: "expense_reimbursement_dir",
    label: "费用报销",
    shortTag: "报销",
    file: "差旅、办公等报销发票",
    formats: "PDF · OFD · XML",
    actionShort: "读取数据 / 逐张核对",
    how: INVOICE_STEP,
    resultShort: "本目录独立核对",
    result: "在本目录的「发票列表」逐张核对。报销目录独立展示，不计入总览的进项票面。避免与成本目录重复放票。",
    customResult: "本目录独立查看，文件不会自动并入公司的进销项票面。",
  },
  bank_flow_dir: {
    key: "bank_flow_dir",
    label: "银行流水",
    shortTag: "流水",
    file: "银行对账单或收付款回单",
    formats: "对账单 PDF/XLSX/CSV · 回单 PDF",
    actionShort: "校验版式与余额链",
    how: "放入整月对账单 PDF 和回单 PDF。使用单表 XLSX 或 CSV 对账单时，在「文件与导入」核对并保存版式。",
    resultShort: "逐笔收支 · 回单匹配",
    result: "到银行流水看逐笔收支与余额。期初余额加收入、减支出得到期末余额。回单用于匹配，不会再加一笔。余额相符后还要核对整月是否齐全。",
    customResult: "在这里查看本目录的银行数据，公司的银行汇总读取主目录。",
  },
  input_deduction_dir: {
    key: "input_deduction_dir",
    label: "进项抵扣",
    shortTag: "抵扣",
    file: "进项勾选清单或抵扣统计表",
    formats: "勾选清单 XLSX · 统计 PDF",
    actionShort: "核对所属期与票号",
    how: "放入用途确认导出的 XLSX 发票清单。统计 PDF 只辅助判断月份。采购发票原件放在成本发票。",
    resultShort: "核对 → 抵扣核对",
    result: "到「核对 → 抵扣核对」按清单所属期和票号比对成本发票。勾选记录不能证明已申报。",
    customResult: "在这里核对文件所属期。公司的抵扣核对读取主目录。",
  },
  payroll_social_dir: {
    key: "payroll_social_dir",
    label: "工资社保",
    shortTag: "工资",
    file: "工资表或社保费应缴明细",
    formats: "仅值 XLSX/XLSM · 文字 PDF",
    actionShort: "确认工资与社保计提",
    how: "工资表用带所属期和表头的 XLSX 或 XLSM，公式先另存为值。社保应缴明细用 XLSX、XLSM 或文字 PDF，图片需另行识别或手工录入。",
    resultShort: "做账 → 工资社保",
    result: "到「做账 → 工资社保」核对应发、扣款、实发和社保金额。首次缺模板时可独立初始化，人工确认后重新生成草稿，付款另核流水。",
    customResult: "这里只预览社保应缴明细，工资确认请使用公司主目录。",
  },
  general: {
    key: "general",
    label: "普通资料",
    shortTag: "资料",
    file: "其他留存资料",
    formats: "任意留存附件",
    actionShort: "按文件浏览归档",
    how: "可单独保存合同、说明等附件，按文件查看。",
    resultShort: "文件管理留存",
    result: "在文件管理中查找原件。",
    customResult: "本目录独立查看，文件不会自动并入公司的进销项票面。",
  },
};

export const STANDARD_FOLDER_ROLES: ReadonlyArray<FolderRoleGuideMeta> = [
  FOLDER_ROLE_GUIDES.cost_invoice_dir,
  FOLDER_ROLE_GUIDES.issued_invoice_dir,
  FOLDER_ROLE_GUIDES.expense_reimbursement_dir,
  FOLDER_ROLE_GUIDES.bank_flow_dir,
  FOLDER_ROLE_GUIDES.input_deduction_dir,
  FOLDER_ROLE_GUIDES.payroll_social_dir,
];

export const GUIDE_MODULES: ReadonlyArray<GuideModuleDef> = [
  {
    id: "overview",
    label: "公司总览",
    shortLabel: "总览",
    group: "core",
    dailyPrimary: true,
    tagline: "一屏核对进销不含税票面、税务台账、银行余额与待办",
    flow: ["主目录已汇总数据", "选期间 · 看异常", "直达月度核对"],
    routePath: "/",
    companySection: "overview",
    subItems: ["期间切换", "票面进销差额", "近 6 月节奏", "待核对事项与银行余额"],
    hotspots: [
      { id: "ov-period", x: 295, y: 28, label: "期间与月度核对", tip: "按单月/季度/全年切换，点主按钮查截至末月资料", anchor: "overview-period" },
      { id: "ov-ledger", x: 130, y: 84, label: "票面三数（不含税）", tip: "只计成本与开具主目录，同票多格式自动合并去重", anchor: "overview-ledger" },
      { id: "ov-tax", x: 332, y: 92, label: "税务台账与抵扣", tip: "对照增值税手工测算与进项勾选核对入口", anchor: "overview-tax" },
      { id: "ov-ops", x: 196, y: 176, label: "待核对与银行摘要", tip: "点待办直达异常原单，右侧同步看各账户余额", anchor: "overview-ops" },
    ],
    tourSteps: [
      {
        id: "tour-ov-period",
        moduleId: "overview",
        moduleLabel: "总览",
        title: "先定期间，再进月度核对",
        tip: "切换单月、季度或全部；点击右侧「月度资料核对」直接查该期间末月完整资料。",
        anchor: "overview-period",
        routePath: "/",
        companySection: "overview",
        requiresCompany: true,
        diagramHotspotId: "ov-period",
      },
      {
        id: "tour-ov-ledger",
        moduleId: "overview",
        moduleLabel: "总览",
        title: "不含税票面与 6 月节奏",
        tip: "三大数字均为不含税票面口径；点击下方柱子可直接跳入对应月份核对明细。",
        anchor: "overview-ledger",
        routePath: "/",
        companySection: "overview",
        requiresCompany: true,
        diagramHotspotId: "ov-ledger",
      },
      {
        id: "tour-ov-ops",
        moduleId: "overview",
        moduleLabel: "总览",
        title: "优先处理待核对与缺月",
        tip: "有缺票字段、待更新汇总或银行缺月时会自动排在左侧，点击即达对应处理页。",
        anchor: "overview-ops",
        routePath: "/",
        companySection: "overview",
        requiresCompany: true,
        diagramHotspotId: "ov-ops",
      },
    ],
  },
  {
    id: "data",
    label: "资料与目录",
    shortLabel: "资料",
    group: "core",
    dailyPrimary: true,
    tagline: "六类标准资料归位、按需读取发票、单票原件核对与账簿",
    flow: ["放入 6 类原件", "读取 / 增量更新", "核对单票与账簿"],
    routePath: "/data",
    companySection: "directories",
    subItems: ["六类资料目录", "发票列表与 10 字段核对", "银行流水与回单", "发票账簿"],
    hotspots: [
      { id: "data-actions", x: 185, y: 30, label: "顶部批量读取", tip: "「读取全部发票」一次扫进销报销，无需切换监控目录", anchor: "data-toolbar" },
      { id: "data-slots", x: 132, y: 102, label: "六类目录各司其职", tip: "发票放进销报销，流水放银行，勾选与工资各归其位", anchor: "data-table" },
      { id: "data-row-ops", x: 334, y: 104, label: "单行查看与更新菜单", tip: "打开列表查票面与单票去向，更新和改名收在菜单里", anchor: "data-table" },
      { id: "data-ledger", x: 200, y: 182, label: "核对后看发票账簿", tip: "切「发票账簿」对照不含税汇总，未计入票按文件名复核", anchor: "sidebar-data" },
    ],
    tourSteps: [
      {
        id: "tour-data-toolbar",
        moduleId: "data",
        moduleLabel: "资料",
        title: "先读取，再核对，不必乱切监控",
        tip: "新放入发票后点「读取全部发票」即可刷新汇总；监控目录只需留给最常收票的那一个。",
        anchor: "data-toolbar",
        routePath: "/data",
        companySection: "directories",
        requiresCompany: true,
        diagramHotspotId: "data-actions",
      },
      {
        id: "tour-data-table",
        moduleId: "data",
        moduleLabel: "资料",
        title: "六个目录各放各的文件",
        tip: "点击「查看发票」可逐张核对原票或查单票去向；增量更新、设监控与改名收纳在右侧菜单。",
        anchor: "data-table",
        routePath: "/data",
        companySection: "directories",
        requiresCompany: true,
        diagramHotspotId: "data-slots",
      },
    ],
  },
  {
    id: "business",
    label: "经营与成本",
    shortLabel: "经营",
    group: "core",
    dailyPrimary: true,
    tagline: "采购均价、期初依据、未开库存测算、待开清单与出入库单",
    flow: ["进销明细 + 期初", "加价规则 · 预填核销", "待开清单与出入库"],
    routePath: "/costs",
    subItems: ["成本分析与开票参考", "项目汇总", "开票草稿", "入库单与出库单"],
    hotspots: [
      { id: "biz-tabs", x: 168, y: 28, label: "五视图台账切换", tip: "默认开票参考，也可查成本明细、项目汇总、校验与规则", anchor: "cost-views" },
      { id: "biz-basis", x: 120, y: 74, label: "三种已开核销口径", tip: "智能核销下实票自动接管预填，绝不重复扣减库存", anchor: "cost-basis" },
      { id: "biz-kpis", x: 240, y: 124, label: "实票 / 预填 / 未开拆分", tip: "并列显示期初依据、实票金额、预填估算与未开参考", anchor: "cost-metrics" },
      { id: "biz-cart", x: 338, y: 174, label: "勾选生成待开票清单", tip: "勾选品目进清单预检拆票，导出官方模板永不自动开具", anchor: "cost-cart" },
    ],
    tourSteps: [
      {
        id: "tour-biz-views",
        moduleId: "business",
        moduleLabel: "经营",
        title: "一套台账串联报价、明细与规则",
        tip: "顶部切换开票参考、成本明细、项目规格与经营规则，右侧计划日期控制计价基准日。",
        anchor: "cost-views",
        routePath: "/costs",
        requiresCompany: true,
        diagramHotspotId: "biz-tabs",
      },
      {
        id: "tour-biz-metrics",
        moduleId: "business",
        moduleLabel: "经营",
        title: "分清实票、预填与期初依据",
        tip: "先选核销口径再看汇总带：实票与人工预填分列展示，点右上「待开票清单」即可拆票预检。",
        anchor: "cost-metrics",
        routePath: "/costs",
        requiresCompany: true,
        diagramHotspotId: "biz-kpis",
      },
    ],
  },
  {
    id: "bookkeeping",
    label: "做账与凭证",
    shortLabel: "做账",
    group: "core",
    dailyPrimary: true,
    tagline: "工资社保确认、科目映射、凭证草稿审核与通用模板导出",
    flow: ["发票·流水·工资", "生成审核凭证草稿", "导出通用/品牌模板"],
    routePath: "/bookkeeping",
    subItems: ["凭证草稿", "工资社保", "库存核对", "税费记录", "映射规则与账套设置"],
    hotspots: [
      { id: "bk-month", x: 298, y: 28, label: "所属期与审核导出", tip: "按月筛选草稿，只有审核通过的凭证才会进入导出计划", anchor: "bookkeeping-header" },
      { id: "bk-list", x: 108, y: 120, label: "左侧凭证逐张审核", tip: "按问题或科目建议筛选，来源依据一键反查月度明细", anchor: "voucher-workspace" },
      { id: "bk-lines", x: 274, y: 118, label: "右侧借贷分录精修", tip: "逐格修改摘要、科目与金额，离开去查资料保留未保存草稿", anchor: "voucher-workspace" },
      { id: "bk-salary", x: 200, y: 188, label: "工资社保独立初始化", tip: "先在工资社保初始化模板并确认，再按提示重生成对应月草稿", anchor: "pillar-bookkeeping" },
    ],
    tourSteps: [
      {
        id: "tour-bk-header",
        moduleId: "bookkeeping",
        moduleLabel: "做账",
        title: "先定所属期，再审后导",
        tip: "顶部切换做账月份与导出按钮；导出前会先展示分月计划与跳过原因，绝不直写外部账套。",
        anchor: "bookkeeping-header",
        routePath: "/bookkeeping",
        requiresCompany: true,
        diagramHotspotId: "bk-month",
      },
      {
        id: "tour-bk-workspace",
        moduleId: "bookkeeping",
        moduleLabel: "做账",
        title: "分栏编辑，去核对也不丢草稿",
        tip: "左侧选凭证、右侧改分录；点击来源去「核对」查原票或银行流水后返回，手改草稿原样保留。",
        anchor: "voucher-workspace",
        routePath: "/bookkeeping",
        requiresCompany: true,
        diagramHotspotId: "bk-lines",
      },
    ],
  },
  {
    id: "review",
    label: "核对与一致性",
    shortLabel: "核对",
    group: "core",
    tagline: "按月全景检查七类资料覆盖、待核发票、回单与进销存勾稽",
    flow: ["七类月度证据", "点格入聚焦明细", "核实后回原位置"],
    routePath: "/review",
    subItems: ["月度资料核对", "异常与一致性", "收付款往来", "抵扣核对", "进销存与同号"],
    hotspots: [
      { id: "rv-matrix", x: 180, y: 78, label: "月度七类覆盖矩阵", tip: "一眼识别哪月缺进销项、银行缺月、回单未配或无勾选清单", anchor: "month-review-matrix" },
      { id: "rv-drill", x: 318, y: 84, label: "点格看单月聚焦明细", tip: "银行 12/12 只看 12 笔真实流水，返回自动恢复原筛选与位置", anchor: "month-review-matrix" },
      { id: "rv-cons", x: 132, y: 174, label: "异常与一致性汇总", tip: "集中处理全公司待核发票、同票多格式差异与错放属期文件", anchor: "pillar-review" },
      { id: "rv-cross", x: 294, y: 174, label: "抵扣 / 往来 / 进销存", tip: "侧栏切换专项勾稽，勾选与余额核查均只读不修改原文件", anchor: "pillar-review" },
    ],
    tourSteps: [
      {
        id: "tour-rv-matrix",
        moduleId: "review",
        moduleLabel: "核对",
        title: "月度矩阵一眼定位资料缺口",
        tip: "点击任意月份与资料格进入全宽聚焦明细，核实后点左上返回即回当前矩阵与筛选位置。",
        anchor: "month-review-matrix",
        routePath: "/review",
        requiresCompany: true,
        diagramHotspotId: "rv-matrix",
      },
    ],
  },
  {
    id: "home",
    label: "首页工作台",
    shortLabel: "首页",
    group: "support",
    tagline: "Notion 风格日/周/月/年待办、截止持续提醒与 12366 办税日历",
    flow: ["记待办 · 定日程", "设截止 · 连日历", "划掉留精确时刻"],
    routePath: "/",
    subItems: ["单击 hi. 清标签回首页", "4 款单实例布局与拖拽分割条", "日程与跨周期截止提醒", "12366 办税日历"],
    hotspots: [
      { id: "hm-brand", x: 46, y: 30, label: "单击清标签 · 双击刷新", tip: "点左上角 hi. 一键清空标签回首页（可撤销），双击只刷当前页", anchor: "rail-brand" },
      { id: "hm-tasks", x: 136, y: 112, label: "Markdown 日程与截止", tip: "定时间设截止后跨周期持续提醒，勾选原地划去记下精确时刻", anchor: "home-task-board" },
      { id: "hm-split", x: 222, y: 112, label: "可拖分割条与 4 款布局", tip: "左右拖拽调比例，空标签右上角可切换镜像、上下或周历嵌入", anchor: "home-layout-trigger" },
      { id: "hm-cal", x: 320, y: 112, label: "12366 办税日历联动", tip: "点击日期同步过滤待办，官方征期一键转为带截止日的待办", anchor: "home-tax-calendar" },
    ],
    tourSteps: [
      {
        id: "tour-hm-brand",
        moduleId: "home",
        moduleLabel: "首页",
        title: "随时回到清净首页工作台",
        tip: "单击左上角 hi. 清空标签回首页（7 秒内可撤销）；双击则只刷新当前所在页面。",
        anchor: "rail-brand",
        routePath: "/",
        diagramHotspotId: "hm-brand",
      },
      {
        id: "tour-hm-tasks",
        moduleId: "home",
        moduleLabel: "首页",
        title: "定日程、设截止、原地划掉",
        tip: "按日/周/月/年管理 Markdown 待办，定好截止后即便切走日期也会在顶部持续提醒。",
        anchor: "home-task-board",
        routePath: "/",
        diagramHotspotId: "hm-tasks",
      },
      {
        id: "tour-hm-cal",
        moduleId: "home",
        moduleLabel: "首页",
        title: "日历双向打卡与布局切换",
        tip: "点日历看征期与当日记录，拖中间细线调双栏比例，或右上角换上下/周历嵌入布局。",
        anchor: "home-tax-calendar",
        routePath: "/",
        diagramHotspotId: "hm-cal",
      },
    ],
  },
  {
    id: "temporary",
    label: "临时识别",
    shortLabel: "临时识别",
    group: "support",
    tagline: "随手拖入零散 PDF/OFD/XML 极速查验，不写入任何公司档案",
    flow: ["拖入零散票", "即刻识别核对", "仅留本窗口"],
    routePath: "/temporary",
    subItems: ["拖放/选择文件", "票面校验与合计", "导出临时清单", "零污染公司资料"],
    hotspots: [
      { id: "tmp-drop", x: 112, y: 108, label: "拖入或选择零散票", tip: "支持批量 PDF/OFD/XML，无需先建公司或切换监控目录", anchor: "rail-temporary" },
      { id: "tmp-table", x: 288, y: 92, label: "即时出票号与价税合计", tip: "自动同票去重并标记字段缺失，方便临时查票报销", anchor: "rail-temporary" },
      { id: "tmp-safe", x: 288, y: 172, label: "安全隔离不留脏数据", tip: "结果仅存在临时会话，绝不修改任何公司文件夹或投影", anchor: "rail-temporary" },
    ],
    tourSteps: [
      {
        id: "tour-tmp-entry",
        moduleId: "temporary",
        moduleLabel: "临时识别",
        title: "临时查几张散票从这里进",
        tip: "点击左栏「临时识别」随时拖票查金额，识别结果完全隔离，不污染任何公司档案。",
        anchor: "rail-temporary",
        routePath: "/",
        diagramHotspotId: "tmp-drop",
      },
    ],
  },
  {
    id: "tools",
    label: "工具与外部连接",
    shortLabel: "工具与 AI",
    group: "support",
    tagline: "按需启用 OCR、电税只读对照、服务器只读挂载、税法库与 AI 助手",
    flow: ["按需开启能力", "本地只读/受控校验", "绝不静默提交"],
    routePath: "/tax-kb",
    subItems: ["全局搜索 ⌘K", "服务器只读链接", "税务知识库", "单文件 OCR", "电税只读核对", "Agent 与 MCP"],
    hotspots: [
      { id: "tl-top", x: 112, y: 66, label: "侧栏置顶三快捷", tip: "全局搜票 ⌘K、服务器只读链接、税务知识库随时一步直达", anchor: "sidebar-pinned-tools" },
      { id: "tl-ocr", x: 292, y: 64, label: "单文件 OCR（按需）", tip: "默认离线关闭；识别扫描发票或社保截图需显式配置后启用", anchor: "rail-tools" },
      { id: "tl-etax", x: 112, y: 158, label: "电税只读核对", tip: "导入离线快照对照申报表差异，仅本地回写，永不自动申报", anchor: "rail-tools" },
      { id: "tl-agent", x: 292, y: 158, label: "Agent 与 MCP（L0 只读）", tip: "配对本机 AI 助手只读查票查法规，写入账套始终关闭", anchor: "rail-tools" },
    ],
    tourSteps: [
      {
        id: "tour-tl-pinned",
        moduleId: "tools",
        moduleLabel: "工具",
        title: "三大高频全局入口固定置顶",
        tip: "跨公司搜票（⌘K）、只读挂载远程服务器、查官方税法库与办税日历都在侧栏最上方。",
        anchor: "sidebar-pinned-tools",
        routePath: "/",
        diagramHotspotId: "tl-top",
      },
      {
        id: "tour-tl-menu",
        moduleId: "tools",
        moduleLabel: "工具",
        title: "更多专业工具收在「工具」菜单",
        tip: "单文件 OCR、电税只读核对与本机 Agent / MCP 配对均在此按需启用。",
        anchor: "rail-tools",
        routePath: "/",
        diagramHotspotId: "tl-etax",
      },
    ],
  },
  {
    id: "settings",
    label: "设置与外观",
    shortLabel: "设置",
    group: "support",
    tagline: "五套皮肤切换、系统正文字体、独立监控启停与脱敏诊断支持",
    flow: ["分清设置作用域", "调外观与监控", "一键导出脱敏诊断"],
    routePath: "/settings",
    subItems: ["外观与图标（5 套皮肤）", "系统正文字体", "运行与监控", "Agent 与诊断"],
    hotspots: [
      { id: "st-scope", x: 96, y: 92, label: "四组设置标明作用域", tip: "每项均注明属于本机全局、此设备界面、当前公司还是监控目录", anchor: "settings-nav" },
      { id: "st-skin", x: 282, y: 66, label: "五套皮肤与字体偏好", tip: "切换浅色/深色/墨潮/小岛与应用图标，并可调节系统正文字体", anchor: "rail-settings" },
      { id: "st-monitor", x: 282, y: 158, label: "独立监控与诊断支持", tip: "启停后台监控、查看状态或导出自动脱敏的支持包", anchor: "rail-settings" },
    ],
    tourSteps: [
      {
        id: "tour-st-entry",
        moduleId: "settings",
        moduleLabel: "设置",
        title: "外观、字体、监控与 Agent 统一管理",
        tip: "切换五套皮肤、设置系统正文字体、查看独立监控与配对外部 AI 助手都在这里。",
        anchor: "rail-settings",
        routePath: "/settings",
        diagramHotspotId: "st-scope",
      },
    ],
  },
];

export const GUIDE_MODULE_MAP: Record<GuideModuleId, GuideModuleDef> = Object.fromEntries(
  GUIDE_MODULES.map((m) => [m.id, m]),
) as Record<GuideModuleId, GuideModuleDef>;

/** Seamless 4-pillar end-to-end daily tour covering the user's most-used modules. */
export const CORE_JOURNEY_STEPS: ReadonlyArray<GuideTourStep> = [
  ...GUIDE_MODULE_MAP.overview.tourSteps,
  ...GUIDE_MODULE_MAP.data.tourSteps,
  ...GUIDE_MODULE_MAP.business.tourSteps,
  ...GUIDE_MODULE_MAP.bookkeeping.tourSteps,
];

/** Main business pipeline nodes rendered in VisualAtlas's interactive blueprint. */
export const PIPELINE_CORE_IDS: ReadonlyArray<GuideModuleId> = [
  "data",
  "overview",
  "business",
  "bookkeeping",
  "review",
];

export const PIPELINE_SUPPORT_IDS: ReadonlyArray<GuideModuleId> = [
  "home",
  "temporary",
  "tools",
  "settings",
];
