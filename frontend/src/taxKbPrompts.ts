// Shared read-only tax prompt templates for "试试这样用" guidance (TAX-06).
// Strictly static & company-PII-free: never interpolates company names, tax IDs,
// invoice numbers, or monetary amounts. Matches the 5 closed MCP prompts in
// src/invoice_hub/mcp/prompts.py.

export type TaxPromptMode = "guided" | "concise";

export type TaxPromptId =
  | "tax_clause_lookup"
  | "tax_policy_compare"
  | "tax_qa_and_solution"
  | "tax_filing_deadline_check"
  | "tax_company_check";

export interface TaxAgentPromptExample {
  readonly id: TaxPromptId;
  readonly title: string;
  readonly tag: string;
  readonly summary: string;
  readonly concisePrompt: string;
  readonly guidedPrompt: string;
}

export const TAX_AGENT_PROMPT_EXAMPLES: ReadonlyArray<TaxAgentPromptExample> = [
  {
    id: "tax_clause_lookup",
    title: "查条款原文与官链",
    tag: "A 级法条",
    summary: "核对法条原文、文号、发布与生效日、效力状态、修订提醒及官方链接。",
    concisePrompt:
      "请用 InvoiceHub 查一下增值税小规模纳税人减免政策的核心条款原文、发文字号、发布与生效日期、当前效力状态及官方链接。",
    guidedPrompt:
      "请先调用 InvoiceHub 的 search_tax_kb（优先传 source_id=\"chinatax_znhd\"、category=\"180\" 或 source_id=\"chinatax_12366_law\" 检索 A 级法规原文）和 get_tax_policy_full 读取增值税小规模纳税人减免政策完整正文，先检查 amendments_and_repeals 修订或废止提醒，再逐字摘录核心条款原文、发文字号、发布与生效日期、效力状态（未知保持 UNKNOWN，不编造）以及 official_url 官方链接。",
  },
  {
    id: "tax_policy_compare",
    title: "对比新旧政策变化",
    tag: "新旧对照",
    summary: "分别拉取新旧两篇完整原文，按维度输出条文变化与施行衔接对照表。",
    concisePrompt:
      "请用 InvoiceHub 分别查出增值税小规模纳税人减免的新旧政策原文，按免税标准、适用税率与施行节点做一份条文变化对照表并附官方链接。",
    guidedPrompt:
      "请调用 InvoiceHub 的 search_tax_kb 与 get_tax_policy_full 分别读取新旧两篇官方政策完整正文及修订关联，不要凭记忆或仅凭标题比较。请按适用范围、税率或优惠标准、施行与废止节点、新旧衔接边界输出条文变化对照表，并逐项标注条款出处和 official_url 官方链接。",
  },
  {
    id: "tax_qa_and_solution",
    title: "实务问题：法规 + 12366 问答双路检索",
    tag: "双路检索",
    summary: "并行核对 A 级法规与 B 级官方实务问答，按四段式输出依据、实操核对与备查清单。",
    concisePrompt:
      "请用 InvoiceHub 帮我查一下跨月红字数电票怎么开具、何时免对方确认以及要留存哪些备查资料，请同时核对政策原文和 12366 问答。",
    guidedPrompt:
      "请对“跨月红字数电票开具条件与留存备查资料”执行双路检索：调用 InvoiceHub 的 search_tax_kb 并行检索 A 级政策原文（source_id=\"chinatax_znhd\"、category=\"180\" 或 source_id=\"chinatax_12366_law\"）与 B 级官方实务问答（source_id=\"chinatax_znhd\"、category=\"181\" 或 authority_level=\"B_OFFICIAL_QA\"），按需补查 source_id=\"chinatax_12366_guide\" 办税指南，并对核心法规调用 get_tax_policy_full 核验全文与修订提醒。请固定分四段回答：一、A 级法定依据；二、B 级 12366 参考口径（仅作辅助参考）；三、实操步骤、适用前提核对与留存备查清单；四、official_url 官方链接与需咨询主管税务机关的待确认项。严禁口算税额、替企业拍板优惠资格或做税收筹划。",
  },
  {
    id: "tax_filing_deadline_check",
    title: "查当月官方办税日历与办税指南",
    tag: "办税日历",
    summary: "核查指定月份官方 12366 办税日历申报截止期；空月诚实提示不推算。",
    concisePrompt:
      "请用 InvoiceHub 查一下当月全国及本省的官方 12366 办税日历申报截止期，并列出主要申报税费种和官方来源链接。",
    guidedPrompt:
      "请调用 InvoiceHub 的 get_tax_calendar 查询目标月份的官方 12366 办税日历（必要时补查 12366 办税指南），列出各税费种申报起止日期、截止期与 source_url 官方链接；若官方暂未公布或当前处于离线缓存模式，请如实提示暂未公布、不可视作无需申报，切勿自行推算征期。",
  },
  {
    id: "tax_company_check",
    title: "结合本公司脱敏画像核对适用前提",
    tag: "脱敏核对",
    summary: "先读本地脱敏画像与缺失维度，再仅以抽象政策词检索原文并逐项核对。",
    concisePrompt:
      "请先读取 InvoiceHub 中本公司的脱敏税务画像，再仅用抽象政策关键词查小型微利企业所得税优惠原文，逐项核对适用前提和缺失证据。",
    guidedPrompt:
      "请先调用 InvoiceHub 的 get_company_tax_profile 读取本公司脱敏税务画像与 missing_fields，再仅用抽象政策关键词调用 search_tax_kb 和 get_tax_policy_full（严禁把公司名称、税号、发票号或金额拼入任何检索词）。请输出逐项适用前提核对表（标注已满足 / 不满足 / 缺证据待核实），如实披露缺失的税费种认定等维度并附 official_url；不要替企业拍板优惠资格、不要口算税额，也不要做税收筹划。",
  },
];

export function getTaxAgentPromptText(example: TaxAgentPromptExample, mode: TaxPromptMode): string {
  return mode === "concise" ? example.concisePrompt : example.guidedPrompt;
}
