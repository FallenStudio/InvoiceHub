# InvoiceHub 接口与运行流程

[架构总图](../DEVELOPMENT_ARCHITECTURE.md#overview) · [任务导航](AGENT_TASK_MAP.md#quick-lookup) · [文件地图](FILE_MAP.md)

- **主流程**　[页面到数据](#core-flow) · [HTTP 接口表](#http-api) · [SSE 事件](#sse) · [运行时序](#sequence)
- **Agent 与 MCP**　[设置和审批](#agent-ui) · [网关与管理](#agent-gateway) · [事件与审计](#agent-events-activity) · [预制任务](#agent-presets) · [配置与重连](#agent-update)
- **业务专题**　[成本工作台](#cost-wave2) · [开票草稿](#invoice-draft-flow) · [税务知识库](#tax-kb-api) · [电税只读](#etax-flow)

## 2026-12-30 全系统导览、BK-02 工资模板初始化、COST-10 金额拆分与 WS-23 单票去向

- **BK-02 工资社保模板独立预览与初始化**：新增 `GET /api/v1/companies/{company_id}/payroll-template/preview`（纯只读，返回 `relative_path`、`action: create|exists`、`tax_file`、`tax_revision`、`salary_months`、`social_months`、`preview_hash`）与 `POST /api/v1/companies/{company_id}/payroll-template/initialize`（同源写保护，传 `{"preview_hash","confirm":true}`，共享 `DRAFT_WRITE_LOCK` 与无覆盖原子创建，已有有效文件保留原字节、损坏返 `409 PAYROLL_TAX_UNREADABLE`、陈旧返 `409 PAYROLL_TEMPLATE_STALE`、并发冲突返 `409 PAYROLL_TEMPLATE_CREATE_CONFLICT`、非法返 `422 PAYROLL_TEMPLATE_INVALID`、服务器只读来源返 `409 read_only_remote_unsupported`，始终返回 `voucher_created: false`）。前端 `CompanyPayroll.vue` 与 `CompanySalary.vue` 在缺模板时开放预览/确认初始化，确认工资或社保后按受影响月份提示前往「凭证草稿」重新生成。
- **COST-10 成本参考金额拆分**：既有 `GET /api/v1/companies/{company_id}/cost-analysis/v2/ledger?view=reference` 向后兼容新增行级十进制字段 `actual_gross`、`estimated_gross`、`estimated_gross_unit_price` 与汇总级互斥字段 `issued_actual_gross`、`issued_estimated_gross`（未知为 `null`，不改原有核销公式与任务包契约）；`CostLedgers.vue` 在 `snapshot.revision === ledger.source_revision && snapshot.pricing_date === date` 时同步呈现 `inventory.opening` 期初依据与品类共用期初。
- **WS-23 已汇总单票去向只读查询**：新增 `GET /api/v1/companies/{company_id}/directories/{key}/invoices/{invoice_key}/ledger-trace?snapshot_revision=...&start=...&end=...`，复用 `company_ledger.py` 单票家族分类纯函数，仅查询当前稳定投影（不扫盘、不刷新缓存目录时间、不切监控目录、不返回本机绝对路径），返回 `status`（`included | outside_period | undated | amount_review | independent_directory | needs_review`）、`direction`、`invoice_month`、`included`、`family_size`、`source_files`（仅文件名）、`reason` 与 `amounts`；版本过期或临时投影返 `409 INVOICE_TRACE_STALE`，非法期间返 `422 COMPANY_LEDGER_INVALID`。`DirectoryInvoices.vue` 在发票号码列与行右键菜单提供只读去向弹窗，保持状态列单胶囊规范不变。
- **全系统三层导览、多标签独立滚动与 WS-20/21/22/AGENT-05**：`VisualAtlas`（顶栏 `?` / 快捷键 `?`）与 `SpotlightTour` 纯只读消费当前状态，零业务写请求；`HomeView.vue` / `CompanyPanel.vue` 按标签与公司子页签独立保存与恢复 `.ws-content` 滚动位置；`stores/homeTasks.ts::loadMoreReminders()` 复用 `deadline_offset` 分别分页加载逾期与即将截止提醒；`stores/workspace.ts::returnContext` 按公司隔离并在切公司时清空；`WorkspaceSettings.vue` 与 `SettingsAgentPanel.vue` 显式标明设置作用域与三步接入就绪态。保持 `API_CONTRACT_VERSION` 不变。

<a id="folder-preview"></a>

## 2026-12-30 公司资料夹识别与录入预览

- `POST /api/v1/companies/detect` 保留原有六类映射、候选和 `plan_hash`。标准及额外目录可带 `formats` 分组计数。顶层 `internal_folders` 列出保留的内部目录。根路径已登记时另附 `registered_company` 的 `name` 和 `subdirs`，向导只展示已保存映射。新字段均向后兼容。
- 当多个名称命中且无标准名时，向导允许先比较月份。选择后重新检测，过期候选可通过「重新检测」清除。登记只使用本次计划和明确勾选项。目录身份变化仍以 409 拒绝旧计划。
- `POST /api/v1/companies/source-coverage` 只检查所选候选。银行分列 `statements`、`receipts` 和 `unrecognized`。抵扣单列 `empty`、未识别表格数 `unrecognized`、`pdf` 和 `statistics`。抵扣的 `months` 只统计有属期的清单。设置页的「填入」只改表单草稿，仍需单独保存。换公司、映射或计划后丢弃旧检查结果。

<a id="folder-guide"></a>

## 2026-12-30 从资料目录到票面金额

- `FolderGuide` 读取检测候选、已保存路径或设置草稿。只有目录表中可见、已存在的本地主目录提供打开按钮。按资料切换引导不发请求、不切监控。自定义资料夹按自身用途展示独立说明。侧栏与总览使用 `relations.visibleSubdirs` 区分本地路径和只读绑定。
- `CompanyCreateForm` 成功后向 `App` 传入本次模式和数量。已有公司资料夹按确认前预览统计已存在的标准用途，沿用后台读取。新建按完成计划的条目数量显示，包括只建部分目录或不选子目录的情况。结果未知只读回原任务。
- 「检查变动」重读目录状态。「读取全部发票」沿用 `refresh-data`，默认选择可见的本地发票类目录，跳过活动监控及只读绑定。银行、抵扣、工资社保按用途显示核对入口。活动目录的「增量更新」仍走原有单目录流程。
- `GET /api/v1/companies/{company_id}/ledger` 的 `sources`、`totals`、`checks_ok`、`excluded`、`merged_copies` 和 `undated` 供总览、账簿与 `LedgerGuide` 展示。单侧不可用时标明原因，不显示该侧金额、差额和双侧趋势。已有的过期汇总标明待更新。表格的期间、日期未识别和期间外张数服从最后成功响应，未提交的筛选草稿不改写结果。接口和计算不变。

<a id="workspace-evidence"></a>

## 2026-12-30 工作区的公司、期间与核对结果

- 首页日历的默认地区与税费入口来自 `companies.selected`，手选地区仍由日历维护。个人任务继续按本机共享。提醒和日历活动以任务的 `scope + period_key` 回到原清单。切换周期立即撤下旧列表，按日期撤下旧活动，只有最新请求可更新视图。
- `CompanyOverview` 将显式月份、所选期间末月、最近资料月按此顺序传给 `/review/monthly?until=YYYY-MM`。进项勾选入口指向 `/review?view=deduction`。银行摘要展示请求期间的合计，`totals.ok` 只描述期间余额关系。读取失败、无对账单和整月资料不足分别提示。
- `WorkspaceConsistency` 切换公司时清空旧报告和原票入口。银行页签读 `summary.bank_issue_count`，涵盖错误、警告和提示。识别未完成、无对账单、存在问题时不显示整组通过。属期错放和待核实目录独立计数，`period_checks[].outside` 单列。目录归属来自活动档案，独立监控运行状态由设置页核查。
- 电税页只在状态返回后展示指标。`snapshots.abnormal_invoices` 缺失时显示“—”，有清单时只数未解除记录。预览不写入，确认仍执行版本、目录及重复回执保护。完成后可分别跳至本机税费、凭证草稿或工资社保。以上只调整既有字段的消费和提示，接口版本不变。

## 2026-12-29 五模块导航、银行逐笔接口与独立月度核对路由（M1 / M2 / M3）

- **跨期余额异常**　`/bank/transactions` 保留 `OPENING_MISMATCH` 及后一期来源。快照返回 `state=partial`，`scope.balance_chain_ok` 和 `scope.complete` 均为假。对应账户和期初所在月的 `ok` 与 `balance_chain_ok` 同步为假。只有包含该账户该月的范围合计才因此失去 `trusted` 和 `complete`。方向与关键词不改变范围合计。
- **银行逐笔流水与回单只读接口（M2）**：`GET /api/v1/companies/{company_id}/bank/transactions`（`include_in_schema=True`，不改变 `API_CONTRACT_VERSION` 与 Tauri 强制握手清单），支持 `dir_key`、`view=flows|receipts|months|sources`、`account_ref`、`start`/`end`、`direction`、`match_status`（`view=flows` 支持 `all|matched|unmatched|ambiguous`，`view=receipts` 支持 `all|matched|unmatched|standalone|undated`；`view!=receipts` 传 `standalone|undated` 或 `view=receipts` 传 `ambiguous` 均返 422）、`q`、`sort`、`page`/`page_size` 与可选请求头 `X-InvoiceHub-Bank-Snapshot`。响应附带经范围与关键词过滤后、分页前的全量 `receipt_counts`（`all/matched/standalone/undated`）与按月独立回单计数 `standalone_receipts_by_month`（供月度核对矩阵直读，不受 200 条页限截断）。底层直接读取 `StatementRow` 原始收支（不复用应收/应付 `/compare` 符号翻转），在全快照上完成 `match_receipts()` 后再过滤分页；快照变化返回 `409 BANK_SNAPSHOT_STALE`，前端清空旧载荷与选择并锁死行点击、预览、翻页、筛选、页签、关联折叠、外部文件导入与无发生确认，仅保留显式重读（重读自动清空失效 `account_ref` 防 422 死锁，失败保持锁定直至新快照成功返回）。
- **对账单 PDF 受控预览接口（M2）**：新增 `POST /api/v1/companies/{company_id}/bank/statement-preview-jobs`、`GET /api/v1/companies/{company_id}/bank/statement-preview-jobs/{job_id}/pages/{page_number}`、`GET /api/v1/companies/{company_id}/bank/statement-preview-jobs/{job_id}/pages/{page_number}/layer`、`POST /api/v1/companies/{company_id}/bank/statement-preview-jobs/{job_id}/keep-alive`、`DELETE /api/v1/companies/{company_id}/bank/statement-preview-jobs/{job_id}`。令牌经服务端随机密钥 HMAC 绑定公司、目录、快照、来源、页码与文件签名，仅允许唯一解析的 PDF 对账单（CSV/XLSX 返回 `page: null` 与 `source_row`，不提供 PDF 预览），每次建任务、取图、取文字层与续期均重验符号链接/junction/stat/SHA-256，源变更返回 `409`、任务失效返回 `410`；原 5 字段回单预览接口保持兼容不变。
- **五模块导航与独立月度核对路由（M1 / M3）**：一级工作区编排为 `总览 (/)`、`临时识别 (/temporary)`、`资料 (/data)`、`经营 (/business)`、`做账 (/bookkeeping)`、`核对 (/review)` + 全局「工具」菜单（单文件 OCR / 电税只读核对 / Agent 与 MCP）与 `设置 (/settings)`，侧栏顶部保留「全局搜索发票 ⌘K」「服务器链接（试验版）」「税务知识库 · 办税日历」，所有旧链接与 `?workflow=`/`?no_skin=1`/`?batch=inbound` 保持兼容。新增 `/review/monthly` 与 `/review/monthly/:month/:kind?until=YYYY-MM` 全宽聚焦路由，银行与回单单元格直连 M2 `BankTransactionTable`/`BankReceiptList`/`BankTransactionDrawer` 单次渲染当月流水（不再并排重复展示应收/应付两套流水）；`CompanyVouchers.vue` 的「核对资料」与来源核对统一导航至 `/review/monthly/...?from=voucher`，通过 `CompanyBusinessHost` `v-show` 保活，返回后保留已选凭证与未保存修订。

## 2026-12-22 财税 MCP 固定提示词、办税日历工具与「试试这样用」引导（TAX-06）

- **MCP 只读 `prompts` 原语**：`mcp/protocol.py` 在 `initialize` 能力声明新增 `"prompts": {}`，初始化就绪后开放 `prompts/list`（拒非法多余参数或非空 `cursor`，返回 5 个封闭提示词目录）与 `prompts/get`（严格校验参数类型、ASCII 地区码/年月、长度上限并拒绝控制字符与换行符，非法输入返 JSON-RPC `-32602`）。提示词由 `mcp/prompts.py` 静态渲染为 `role: "user"` 数据边界消息，不读私有业务文件、不联网、不绕过后续任何 `tools/call` 配对、策略、脱敏或审批校验。
- **L0 只读办税日历工具与税务参数收口**：`mcp/tools.py` 新增 `invoicehub.get_tax_calendar`（归属 `tax_kb` 模块，统一集成线总工具数 29 项），必填 `month`（ASCII `YYYY-MM`），可选 `region_code`（默认 `000000`）与 `local_only`（默认 `false`），拒绝与通用 `period` 冲突。9 项 `tax_kb`/`tax` 工具继承 `TaxArguments` 允许省略 `target_id`，由已认证 `AgentGateway._call` 严格绑定配对目标 `agent["target_id"]`（显式传错目标或活动 `watch_dir` 切换后仍返 `SCOPE_DENIED`，15 项基础工具与 `wait_for_events` 保持 `target_id` 必填）；`search_tax_kb` 在参数 Schema 明确声明 `category`（`180`–`184`）须与 `source_id="chinatax_znhd"` 同时传入。`AgentGateway._dispatch` 调用 `TaxKnowledgeService.calendar(month, region_code, local_only=...)`；`AgentRedactor.filter` 在 `redacted` 模式下仅对 `get_tax_calendar` 放行公开日历字段（豁免 `items[].authority_name`）及仅对 `get_tax_policy_full` 放行公开法规附件 `document.attachments[].name` 与 `size_bytes`，仍先执行 `denied_fields` 与 `summary_only`，绝不放宽 `insight`、顶层 `document.name` 或其他工具。
- **适配器双路 `SKILL.md` 与前端引导**：`agent_adapters.py` 升级随客户端安装的 `SKILL.md`（固化脱敏拆词、A/B 双路检索、全文与修订核对、四段输出与禁口算/拍板/筹划红线），保留三代官方 `SKILL` 哈希记录支持旧安装 `refresh` / `remove` 与用户手改 `409` 拦截。前端 `TaxAgentPromptExamples.vue`（消费 `taxKbPrompts.ts`）分别挂入 `SettingsAgentPanel.vue` 与 `TaxKnowledgeBase.vue`（顶部默认折叠，不挤占 390px 首屏），支持模式切换、一键复制与剪贴板失败只读文本框兜底，严守零 `<code>` 与零公司 PII。

<a id="voucher-import-check"></a>

## 2026-12-22 捷锐导出与序时账隔离核对

AUTO-03C-6a 在“编辑分录”提供“各行摘要追加票号”。单一进销项来源与原票一致、票号为 8 至 20 位数字且无未决标记、导出或更正时可用。核对后手动保存，默认短摘要不变。

九列导入后序时账可搭配 `--suppliers 隔离副本/供应商.tsv`。另从独立辅助账按供应商核实本批分录，整理为 UTF-8 制表符文本，首行按顺序为“日期、科目编码、凭证号、摘要、借方、贷方、供应商”。使用实际科目编码和独立核实的供应商名，不含小计、期初或余额。该文件是核对用格式，不能直接使用未整理的第三方表。无独立依据时保留待核对。

运行 `python -B -m pytest -q tests/test_voucher_import_check.py` 可在临时公司复现单张接号、两张连续导出、异常对照和重新生成。仅合成数据，无需登录。

安装项目开发依赖后，以下命令只读显式指定的隔离副本。示例文件名为占位，导出文件须保留原名，与对应的 `已导出凭证.json` 同目录。张数、最大号来自独立基线，不能从待验文件推定。

```sh
PYTHONPATH=src python -B -m scripts.dev.voucher_import_check --month 2026-07 \
  --export 隔离副本/捷锐导入_2026-07_示例.xlsx \
  --before 隔离副本/导入前.txt --before-count 1 --before-max 1 \
  --after 隔离副本/导入后.txt --after-count 2
```

- 序时账要求 UTF-8、单月整月、制表符分隔，依次为日期、凭证号、摘要、科目编码、科目名称、数量、外币、借方、贷方。支持无表头九列。日期如 `2026-07-31`，凭证号如 `记-002`，数量可带空格和单位，外币须空。零张基线显式提供空文件及两个零。
- 另有独立供应商证据时，可在隔离副本中按以上九个准确列名加第十列“供应商”，必须带表头。此扩展只用于本脚本，不作为捷锐原生格式或工作区生成输入。导入前后非空基线须同口径。
- 省去两个导入后参数仅得 `precheck_only`。文件一致为 `files_match`，两者退出码 0。需人工核对为 `review`，退出码 1。副本无效为 `invalid`，退出码 2。脚本只输出 JSON，不写业务状态，不触发导入。

## 2026-12-22 月末结账前核查

- `GET /api/v1/companies/{company_id}/month-review/closing` 仅读本地公司。传必填月份 `month=YYYY-MM` 和可选现行审核表名 `draft`。仅一份表覆盖该月时可自动定位，多份时列出选择提示。无表仍核对原始资料。非法月份或文件名返回 422，远程绑定、核对期间公司或记录变化返回 409。
- 响应含 `company_id/month/draft/drafts/revision`、本月凭证张数 `voucher_count`、已记录更正结果张数 `closed_corrections`、分组计数 `counts` 和逐项 `items`。每项有 `group/code/title/detail`。按 `kind/keyword` 查资料，按所选表的 `month/number/revision` 重读凭证，按 `related` 切换到有未办结更正的其他现行表。损坏或缺失时展示未核对范围。
- 月度核对可只读查看分录，凭证页跳到对应凭证。原操作页处理后点击“重新核验”重读服务端。检查无保存、导出或账套操作。

## 2026-12-22 人工科目建议与分歧复核

公司凭证审核表详情可在 `vouchers[].lines[].advice` 返回建议。字段包括状态 `suggested` 或 `conflict`、往来单位 `party`、原因 `reason` 和候选 `options`。每个候选列明科目编码、名称、使用次数、最近导出的期间和凭证号、修改前编码、修改说明及是否需要供应商。原表不全时可只返回原因。建议不参与生成或来源校验。

用户选择填入后，只修改页面待保存字段。保存、审核和导出仍各自核验。工作区绑定来源的审核表在正式写出后用 `learned` 返回本次记录的人工选择条数。预览、重复跳过和被拦截月份不新增样本。

## 2026-12-22 多账户、多税种与跨期冲销凭证

<a id="voucher-account-credit"></a>

公司凭证页首次生成创建 `做账草稿/申报数据.json` 模板。在原文件顶层补充下列两个可选对象，保留原有工资、社保、申报等字段。以下为合成片段，编码以本公司启用的银行存款末级为准。

```json
{
  "银行科目": {"000001": "100201", "000002": "100202"},
  "红字原票": {"90000000000000000002": "90000000000000000001"}
}
```

多户填完整账号到科目编码，红字填红票号到原蓝票号。重新生成时包含蓝票和退货月份。已读回月份的冲销须单独人工核对。跨期勾选可选含完整票号及待认证借方的前期序时账，或一起生成购入月。首次生成不依据银行回单推断已申报。旧版来源为「缴税回单」的月份需核实金额、状态并更新来源后再生成。

原有 `evidence[]` 增加缴款明细、序时账及相关蓝票。多户流水显示尾号。预览和写出通过 `months[].blocked_reason` 与 `errors` 分别说明关联或缺单问题。工作区依据重新生成的凭证关系检查同批可写或此前导出的内容，命令行不提供红票冲销导出。

## 2026-12-21 凭证审核体验与生成准确性

公司审核表读取和保存响应增加 `excluded_invoices[]`。本期开票但序时账已核对或人工改至表外时，返回开票月份 `month`、票号 `number`、类别 `kind`、含税金额 `amount` 和 `reason`。记录由本次核对重建，旧表和来源失效时不推测。银行月份问题随逐张 `errors` 返回，保留只读核对表。

导出预览 `months[]` 增加待审核 `pending`、明确不导入 `excluded` 和已导出跳过 `duplicates`。每月实际写出看 `plan`。审核表版本在来源复查后再次核实，预览和确认均复用已检查的分录。搜索与队列筛选不改变导出月份。无可写计划时不能确认，结果不明时只查原公司回执。

## 2026-12-21 凭证备份空间与历史核查

本机公司 `GET /api/v1/companies/{company_id}/voucher-archive` 接受 `kind=metadata|workbooks` 和从 1 开始的 `page`，默认配套文件首页。返回两类 `count/bytes`、当前分类的 `page/pages/more`、`structure_issues`、`items`，以及 `active/partial/warnings`。每项含审核表、修改时间、字节数、关联状态与异常原因。无目录可为空，扫描部分失败须提示。来源已绑定服务器返回 409，参数错误 422，公司草稿根无法核查或关联变化 503。只读查询不触发恢复。

凭证页按需打开，切换公司、文件或离开时关闭。可从历史审核表转至已有同名备份只读页，不改变选中的审核表。恢复预览保留内部 `batch/plan_hash` 用于查询与确认，页面显示具体动作和业务值。月度核对、开票、报价、电税、设置和经典做账页同样以业务信息显示，内部确认参数不变。经典做账先获取账套设置，缺少绑定资料时不发起目录查询。

## 2026-12-21 配套文件备份与人工确认恢复

本地公司 `GET /api/v1/companies/{company_id}/voucher-recovery` 只读返回 `none`（无记录）、`blocked`（无法核实）、`consistent`（整组一致）或 `ready`（可预览恢复）。可带 `batch` 查询原批次，不能由历史批次发起恢复。仅 `ready` 返回 `plan_hash`、方向与两份文件的现状、目标和动作。已绑定远程来源时读写均拒绝。

同路径同源 POST 只收 `confirm: true` 和 `plan_hash`。在草稿写锁内重建计划，格式错误 422、版本冲突 409、读取异常或恢复结果不明 503。逐份变更后整组重验，清除核对记录，返回 `restored`、批次、表名及是否原本无表。回执丢失时先查询原批次，核对三份现行文件。只剩部分差异时必须重新确认，不能重放。首次生成未留下工作簿也能从凭证页进入。

## 2026-12-21 凭证发布中断与重连核查

工作区重生成与改记入期在更新共享参数前，先将写入前后版本摘要存入 `做账草稿/.凭证发布核对.json`。替换后复核文件组，只有确认写入完成或明确未替换且已成功撤回配套改动才能移除记录。替换结果未知或回滚失败保留记录，返回 `VOUCHER_DRAFT_WRITE_UNKNOWN`（503）。

重连后读审核表和月度关联、写入或导出前均核对残留记录。混合版本或记录损坏时返回 `VOUCHER_DRAFT_UNREADABLE`（503），列出能确定的版本差异。已有表的列表通过 `index_errors` 披露，首次生成中断且列表为空时直接报告异常。历史备份仍可只读核查。完整旧版或新版允许读取，GET 不清理、不补写、不重放。后续显式保存或生成时才清理已核实的残留记录。

## 2026-12-21 凭证连续翻页与写入中断核对

复核事件接口仍每页 20 条，现行表和历史备份按各自修订读取。首查完整校验，翻页命中仍需核对原件。修订变化返回 409，已移走的备份返回 404。备份目录及备份分录筛选不使用事件缓存。

草稿 PUT、重新生成及改记入期在替换报错时核对当前文件。与本次候选一致且不同于旧版，可按已写入处理。原版未变按失败处理。无法区分、保存后无法读回或配套参数回滚失败返回 `VOUCHER_DRAFT_WRITE_UNKNOWN`（503）。页面遇到失联、超时或服务端结果不明后禁用重复提交，点「查询审核表」只读回目标，生成和改期先刷新文件列表并匹配目标文件名。读取失败仍锁定，重新读到仅供人工确认。

## 2026-12-21 大型凭证工作簿稳定性

草稿详情与月度核对使用同一只读工作簿读取凭证和核对页。普通保存和单张恢复在候选写完后再次核对原文件，重新生成在发布参数前及替换原表前分别核对。当前表内容变化、移走或变为链接时拒绝替换，返回 `VOUCHER_DRAFT_CONFLICT`（409）。重生成末段冲突回滚本次参数及记入期调整。复核列重复、断段或发现无对应表头的记录时拒绝读取、保存和重生成。请求体和响应结构不变。

## 2026-12-21 复核记录分页与损坏审核表核查

`GET` 和 `PUT /api/v1/companies/{company_id}/voucher-drafts/{name}` 可选 `compact=true`。工作区使用该模式，返回 `review.event_count` 与空 `events`，保留问题、对照和更正信息。不带参数兼容原完整响应。

- `GET /api/v1/companies/{company_id}/voucher-drafts/{name}/events` 传 `revision/month/number` 和从 1 开始的 `page`。最近记录在前，每页 20 条。查看备份时另传 `backup`，版本取所选备份的修订值。
- `GET /api/v1/companies/{company_id}/voucher-drafts/{name}/backups` 按修改时间倒序列出同名备份，每页 8 份。再传 `backup/revision`，返回该文件内每页 8 张凭证的历史分录和复核状态，可用 `keyword` 匹配月份、凭证号或来源。两类分页均返回 `items/page/more/total`，列表另有 `warnings`。
- 读前读后核对所选文件。候选消失或凭证不存在返回 404，版本变化返回 409，无法解析返回 422。查看备份不要求当前表能被解析，未提供从本入口写入、审批和导出的方法。

## 2026-12-21 跨表差异与单张凭证恢复

公司草稿列表在多表时随每份文件返回 `version_revision` 和 `version_issues`。页面仅使用与当前审核表相同版本的摘要。`GET /api/v1/companies/{company_id}/voucher-drafts/{name}/versions` 接受 `revision/month/number`，可传 `history=true` 和从 1 起的 `page`。返回文件总数、是否还有下一页、当前页唯一匹配的凭证、限制原因及无法核对的警告。历史备份与现行草稿分开查询。

原草稿 PUT 的 `vouchers` 只能提交一张 `action=restore`，需说明 `note`、当前表修订及 `version` 中的 `file/revision/history/confirm=true`。服务端重新列举、读取和复核两份文件，先生成临时候选，再校验备份，最终替换当前表。返回 `restore_backup` 文件名。当前表冲突返回 409，候选失效或无法安全写入拒绝操作，未知结果只读回。

## 2026-12-20 凭证异常处理、复核历史与导出更正

草稿 GET 返回每张的 `review`，包括未解除问题、说明、时间线、上次修改前与自动值的差异、原导出摘要和更正状态。PUT 沿用 `revision` 与 `vouchers`，常规编辑可附 `note`。复核动作按月和凭证号单独提交 `action`，不能与改行、审核合并。`flag` 要求 `category`，`flag/resolve/note/correct/finish` 必须说明，`undo/reset` 说明可选，最多 500 字。版本过期拒绝重放，校验失败不落盘。

已导出凭证先 `correct` 再修订，`finish` 记下人工结果并标为不导入。改记入期接口写公司调整前核对已导出的业务。原导出文件和日志均不由更正动作重写。异常入口将发票号和开票月带到月度核对，返回后仍以草稿记入期为准。

## 2026-12-20 自动化凭证与当期来源核对

沿用公司 voucher-drafts 接口。生成收集两个角色的本机投影和银行目录。GET 及点击来源时只读重建，返回 source_error、逐张 source_errors 与 evidence。PUT 通过、预览和实际导出重验。失配时停用静态核对表。改记入期携带 draft_revision 及调整版本，在锁内先生成候选表，发布失败还原参数与调整。导出请求 month 限定 after 的键，dry_run 返回 plan 的月份、张数、借方合计、起止号和原草稿号。预览样例按 plan 草稿号与实际分录顺序回查。银行对账只关联本次凭证或补记行，不以同号指向账套已入账行。结果不明仍按 request_id 查询。

## 2026-12-19 网银文字 PDF 与回单字段核对

- 公司银行目录先取 `GET .../bank-layouts?files=1`。识别结果可带 `baseline`。对未确认文件调用 `POST .../bank-layouts/preview`，凭 `file_ref` 读取同一份有界原件。返回 `kind`、原始列与表外标签、样例页码、词典建议、当前选择、断点、阻断原因及账期核对。回单沿用 `balance_chain.ok` 表示字段校验，方向为 null，界面单列回单提示。
- 仅含活动目录的公司可获得 `agent_target`。调用 `invoicehub.bank_layout_preview` 传 target_id、company_id、file_ref，首次可省略 mapping，随后提交完整字段到零基列号的映射试算。脱敏结果含列特征、允许字段、映射、断点行号和是否相符，完整级别可读表头，均不返回样例、路径或保存哈希。
- 点击带入建议以 `use_agent=true` 重新预览，沿用当前公司、文件引用、字节哈希及修订。文件引用 10 分钟，试算缓存与保存计划各 5 分钟。用户确认后才以独立计划提交 `POST .../bank-layouts`，服务端复核来源与映射。后续账簿、勾稽、草稿及显式指定公司的 CLI 复用同一解析器。回单不增加收支。

## 2026-12-19 月度核对、收付款分摊与凭证追溯

- `GET /api/v1/companies/{company_id}/month-review` 只读本地公司的七类来源、已识别月份、统计表、草稿文件名和核对记录，返回 `revision`、`scope`、`today`、`sources`、`empty`、`drafts`。进入总览不触发写入。存在服务器来源绑定时不开放本地核对写入或选表。
- `PUT /api/v1/companies/{company_id}/month-review` 限同源。必须带本轮读取的 `revision`、`scope` 和 `confirm=true`。`action=empty` 传资料类别 `kind`、`month`、`enabled`，确认时还需目录 `identity`。`action=allocate` 传 `side`、`flow`、发票键到金额字符串的 `lines` 及比较结果的 `token`，显式空对象只用于解除同方向已有分摊。成功后返回公司 ID、新修订号与 `ok`，各视图重读。响应丢失只查询，不重发。
- `compare` 的往来结果增加 `allocations`、`stale_allocations` 和行级 `allocation`。只有本机来源已就绪且自检通过的全期间结果可返回 `allocation_token`。选填 `draft` 必须是本公司草稿文件名。原始记录按凭证、回单、票款关联 ID 返回 `steps`，保留未关联或冲突说明。`MONTH_REVIEW_INVALID` 为 422，超限为 413。`COMPANY_STATE_CONFLICT`、`MONTH_REVIEW_CHANGED`、`MONTH_REVIEW_UNREADABLE`、`MONTH_REVIEW_UNAVAILABLE` 和 `MONTH_DRAFT_UNAVAILABLE` 为 409。
- 目录归期使用公司版式和文件内容。生成移动计划重新解析，确认前再核对版式、监控范围、目录与文件签名。只读检查不会搬动文件。销项“查计划”经 `with_sales=true` 查历史，继而只读所选计划与候选明细。

## 2026-12-18 月度资料核对与开票衔接

- `POST /api/v1/companies/source-coverage` 接受 root_dir、key、candidate，只读当前检测列出的一个流水或抵扣目录。返回主体、月份笔数、候选文件数及余额问题或空表与 PDF 数。不会注册、改映射或切监控。
- 公司总览全部期间复用 ledger。展开后读取 detect、compare 及带 local_only=true 的 payroll，跳过 OCR。切换月份保留跨月匹配，切公司或更新来源时废弃旧请求。
- 目录按钮调用原生多选文件控件，发票目录优先 PDF/OFD/XML，确认前沿用 import-preview，之后逐文件 upload。结果未知不重发。活动目录触发重汇总，其他本地票夹交给公司刷新。银行版式与属期列表在无待确认编辑时刷新。
- `GET /api/v1/invoices/preview-jobs/{job_id}/files/{file_number}/pages/{page_number}/layer` 和 `GET /api/v1/temporary-recognition/files/{file_id}/preview/pages/{page_number}/layer` 沿用各自的源身份与页码校验，返回不缓存的文字坐标。经典和 Vue 票面可独立于文字层渲染。
- `GET /api/v1/companies/{company_id}/invoicing/draft/plans?with_sales=true` 在计划列表附加 `candidate_numbers`。已回填的按票号查询，其余按购方与日期匹配。销项不可用时返回 null，仍保留计划供回查。
- 已通过预检的拆票逐张进入 DraftDesk，按公司、来源、库存版本与日期重读选行。查看计划时 `GET /api/v1/companies/{company_id}/invoicing/draft/plans/{plan_hash}/candidates` 仅对本地新鲜销项提供差异提示。写入结果未知时仅查询原计划。

## 2026-12-18 税务检索与提案回执

`search_tax_kb` 将 `scope/page/limit/source_id/category/topic_id/browse/sort_by` 转交同一知识库服务。单源官网翻页须指定 online 和来源，排序范围见 `sort_scope`。税种标签仅接受 local，错误组合返回 `TAX_KB_FILTER_INVALID`。来源状态按所选地区与单源或综合节点读取。全文支持 `local_only`。导读省略版本时用 `external-v1`。提案返回 `pending_approval` 和 `request_id`，人工批准或查询同号已保存回执后触发 `workspace:tax-kb-updated`，仅重读当前全局笔记页，保留筛选、页码与公司草稿。

<a id="agent-update"></a>

## 2026-12-16 客户端配置与网关更新

`GET /api/v1/agents/adapters` 保留配置文件存在性 detected 和写入事务 state，新增 binding。missing 表示无条目，current 表示与当前托管入口相符，manual 表示手动配置相符，external 表示非托管同名配置，outdated 表示本实例托管入口或 Skill 需要更新，conflict 表示安装后被改动或缺失，invalid 表示无法安全解析。仅文件存在不能证明已加载工具。预制任务页面阻止已明确缺失、冲突、损坏或待更新的默认入口继续生成指令。

`POST /api/v1/agents/adapters/preview` 和 `POST /api/v1/agents/adapters/apply` 增加 refresh。沿用安装及移除的预演和确认流程。当前无变化时返回 ADAPTER_ALREADY_CURRENT。入口变更后提示重启客户端。

网关取得私有端点后发布启动标识。带显式运行目录的新 stdio 进程在初始化后每两秒检查标识，变化后发送 `notifications/tools/list_changed`，无需事件订阅。每次 `tools/list` 优先通过已认证短会话的 `catalogue` 读取运行中网关的封闭工具目录，离线或未获连接时仍可列出本地工具。已有连接在业务请求发送前核对启动标识及无副作用的 ping，必要时重建认证会话。工具调用发送后发生错误不重放，资源订阅中断需客户端重新建立。

<a id="agent-presets"></a>

## 2026-12-15 预制任务的两个入口

客户端直接发起时，stdio 工具目录共 27 项。四个 `invoicehub.preset_*` 别名按[任务表](../AGENT_ACCESS_DESIGN.md)映射到基础工具。仅发票汇总可带开票月份，不接受自选目录、公司或明细级别。发票汇总成功时，MCP 返回的 `structuredContent` 和 `content[0].text` 仍为同一份摘要及其 JSON。另附 `content[1].text` 中文标签，仅展示已返回的字段，null 显示为未知。失败响应、其他工具与回执不变。

从设置页发起时，同源 `POST /api/v1/agents/presets/prepare` 收 `{agent_id, tool, period?}`，返回 `{receipt_id, expires_in, prompt}`。指令由服务端按回执生成。

点击「复制并打开」同时复制并调用 `POST /api/v1/agents/presets/launch`。仅接受 `{receipt_id}` 和显式回环同源 Origin，启用宿主时还须固定来源。只允许未过期、当前配对及活动目录的 waiting 回执。系统按配对来源处理，WorkBuddy 只请求打开，Codex、Claude Code 使用与复制内容相同的草稿。返回 `launch_status`，取值为 submitted（系统接收）、unavailable（打开失败）、disabled（禁用）、unknown（超时）。重复请求返回 409。网络错误和超时均不重发。复制与派发分别提示，均不能确认窗口和执行状态。

用户在客户端确认发送后由配对端在 MCP 参数中原样带回 `receipt_id`。同源 `POST /api/v1/agents/presets/receipt` 只收 `{receipt_id}`，返回 waiting、running、completed 加 summary 或 failed 加 error_code。页面可见时每 4 秒查一次，异常停查。过期返回 PRESET_EXPIRED，重复消费返回 PRESET_ALREADY_USED。三个接口均不能代替客户端执行任务或提交结果。

<a id="etax-flow"></a>

## 2026-12-14 AUTO-04 本地电税证据

`GET /api/v1/etax/guardrails` 返回三色边界、禁读区与动作词。公司接口均为私有、禁止缓存。POST 限同源 application/json 对象、2 MiB、无重复键。请求不传操作控件、路径、凭据或主体明文。错误只读 `error.code`，不回显载荷。`guard()` 分层校验：`CREDENTIALS`、凭据禁读区与红区完整业务模块名在全部键名和字符串值中递归硬拒；短动作词在全部键名、非证据字段及归一化后与动作词完全相等的独立值中硬拒，仅顶层 `snapshots` 下的精确只读证据字段（`todos[].item`、`filing_window`、`qualifications`、`tax_types`、`abnormal_invoices[].reason`、`financial_receipts`、`income_certificates`、合法税种的 `receipt_id`、`social[].insurance`）允许“申报期”“已申报回执”等正常业务描述。拒绝载荷不在响应、日志或审计中回显。

| 方法与路径 | 输入与效果 |
|---|---|
| GET `/api/v1/companies/{company_id}/etax/state` | 取 revision、绑定、snapshots 与 applied_previews。超时查已应用哈希，禁止盲重试 |
| POST `/api/v1/companies/{company_id}/etax/subject/bind` | subject_fingerprint、revision（首次 0）、confirm 为 true。换主体清空旧暂存 |
| POST `/api/v1/companies/{company_id}/etax/snapshots` | 指纹、revision、非空 snapshots。按种类更新，异常清单不能靠省略解除 |
| POST `/api/v1/companies/{company_id}/etax/reconcile/prefiling` | 指纹、period。返回 fields、warnings、draft_status、deduction_blocked、flags、blockers 和本地 references |
| POST `/api/v1/companies/{company_id}/etax/writeback/preview` | 仅指纹。服务端从 postfiling_receipts 形成 changes、preview_hash、tax_revision、declaration_revision 与 receipt。仅社保变更时 tax_revision 不变 |
| POST `/api/v1/companies/{company_id}/etax/writeback/confirm` | 指纹、confirm 为 true、预览哈希与双版本。锁内重算后写税费（仅税种变更）、社保与回执；纯社保确认不创建或改写税费记录，只写申报数据，重复应用返回 409 |

所有 POST 可携带 identity_switched。为真时返回 409 ETAX_IDENTITY_SWITCHED，除绑定外未绑定或指纹不同返回 409 ETAX_SUBJECT_FINGERPRINT_MISMATCH。仅读本地公司。`prefiling_form` 可选 `output_sales` 与 `input_amount` 核对销售额和进项额；`warnings` 合并账簿与抵扣清单警告，并明示 source_stale、source_never_built、undated_invoices 等状态，不把过期缓存当作最新对平。ETAX_RECOVERY_REQUIRED 时停止写入，人工核对草稿目录的 `.电税回写中.json` 中前后哈希、两份目标、回执及根目录可能留存的 `.电税原税费记录.bak`（写入前原字节的原子备份，不依赖硬链接），确认一致后再处理残留。禁止自动申报或付款。

前端工作台（`AutomationEtaxReadonlyView` / `etax/EtaxDesk`）消费上述 6 条公司接口与 `/api/v1/etax/guardrails`：按 `companySourceKey` 隔离公司并拒绝只读服务器来源；离线 JSON 导入客户端预检 2 MiB、重复键与非字符串数值，表单空值一律转 `null` 不冒零；主体换绑与回执回写均经 `WsModal` 二次勾选确认；任何暂存/换绑/身份漂移立即清除旧分差与旧预演；写入遇超时、5xx 或 `409 ETAX_CONFLICT` 时锁定写入并仅执行只读 `GET /state` 核对 `applied_previews`，经人工确认解除，绝不自动重发；确认回写成功后派发 `workspace:company-refreshed` 刷新已缓存的 B8 税费与工资社保页。

## 2026-12-15 v1.2 缺陷与衔接收口（`codex/v1.2-closure`，未合流 N2）

2026-12-15 在 `codex/v1.2-closure` 完成 BUG-09 合成收口与三轮视觉 QA 签收，`GET /api/v1/skins` 重新列出 website-dark、ink-pulse、animal-island 与用户导入项；两款装饰皮肤的启用、文件 API 与同名导入 409 冲突检查恢复，旧选择照常生效（N2 合流前仍保持临时隐藏）。两款皮肤的全部经典裸元素与容器规则（含 `button`/`.btn`/`.panel`/`.banner`/`input`/`select`/`textarea`/`.tabs`/`.tab`/`.shell` 等）统一改用零特异度 `:where(body:not([data-page="workspace"]))` 隔离并移除底部高特异度按钮覆写锤，让 `styles.css`、`prototype.css`、`costWorkbench.css` 及 `WsModal` 的语义态自然生效；`animal-island` 将 `--ws-accent-ink` 与 `--ws-primary-ink` 均调为 `#10111a`（对比度 ≥4.5:1），经典首页 `.watch-dir-history__label` 调为 `#5a3b24`；390px `CostCart` 抽屉满宽、表单字段垂直堆叠且 6 列拆票表有界横滚。公司登记 `POST`/`PATCH /api/v1/companies*` 新增可选三字段 `region_code`（ASCII 6 位数字字符串）、`accounting_standard`（`small_business`/`enterprise`）与 `industry`（≤60 非控制字符），在 `company_detection.py` 建目录前即预校验，非法值返 422 且无部分写入。

### 2026-12-14 皮肤可见性与应用图标

- 经典页与 `/workspace` 深链接首屏注入 `#appIconLink`，`/favicon.ico` 仍为 204。设置 PUT 成功后立即重绘，其他工作区收到 `app_icon.updated` 或 SSE 建连、重连时 GET 读回。通知列表读取时补同步启动期间未送达的角标，成功的相同计数去重。
- 宿主在主线程串行提交，失败回滚并拒绝 RPC。Windows 主窗与打印窗共享当前大小两种句柄，macOS Dock 与菜单栏使用同一合成结果。详见[宿主规则](rules/TAURI_HOST.md)。

<a id="cost-wave2"></a>
## 2026-12-14 成本工作台（COST-09 / AUTO-05 波次 2）

- 公司级 `CompanyCostsV2` 默认打开开票参考。其余入口为成本发票明细、项目规格汇总、发票校验、经营分析与规则。后者懒加载八种工具。工作区不挂载经典成本页，独立 `/costs` 仍可用。
- `CostLedgers` 按[波次 1](#cost-wave1)传计划日、视图、口径、关键词和页大小。仅续页带台账版本，409 提示并回读第一页一次。来源和历史弹窗只将有效 `preview_ref` 与计划日交给公司预览接口，`SourcePreview` 接管作业。服务器来源不开放写入、预检或导出。
- `CostEdit` 用完整同版本预填表合并单行，别名、商编走核准档案，行级加价率与五类模板走规则文件。各自先预览再显式确认。合同价仅传本次试算。编辑行级加价率时优先回填同版本的规则原值，避免反复保存舍入后的有效加价率。规则版本变化时阻止旧的整份草稿覆盖行内修改。
- `CostCart` 按购买方票组、可选税率组织 `invoices[]`。必要字段齐备后延迟请求后端价格提示，显式预检才展示可执行操作。含税与除税单价分别保留，编辑使旧结果失效。复制 `/2`、上传空白模板并导出、同步预填各自独立。单票明细模板与高级预检保留 `/1`，不自动开具。
- 占位只提交本次请求及包哈希。撤销仅限待核销或部分核销记录，携带列表双版本，二次确认。409 或结果不明只回读列表并提示用户，禁止自动重发。

<a id="cost-wave1"></a>

## 2026-12-13 公司成本台账与多票清单（COST-09 / AUTO-05 波次 1）

[工作台路由](../../src/invoice_hub/api/routes/cost_workbench.py)与[成本路由](../../src/invoice_hub/api/routes/costs.py)使用同源请求。新接口禁缓存，POST 用 JSON，通常上限 2 MiB，模板导出 15 MiB。绑定服务器只读台账，不提供推荐、原票文件、批次或多票预检导出。409 重新读取，422 展示阻断原因，结果未知先查批次。

| 方法及路径 | 波次 2 消费契约 |
|---|---|
| `GET /api/v1/companies/{company_id}/cost-analysis/v2/ledger` | `view` 取 details、project、reference（默认）、checks。`basis` 取 smart（默认）、actual_only、manual_only。`pricing_date` 默认今天，`q` 空格分词全部命中，`page` 从 1 开始，`page_size` 取 30、60、100。续页带原 `revision`，切换条件重取。`total/items` 为筛选结果数与本页，完整 reference 另有跨页 `summary` |
| `POST /api/v1/companies/{company_id}/cost-analysis/v2/ledger/preview-jobs` | 传台账 `pricing_date, preview_ref`。来源 `sources[]`、历史 `history.invoices[]` 只返回本公司对应活动目录的不透明引用，缺失时禁用。重验目录、票号、来源版本与日期，沿用原票预览任务响应 |
| `GET /api/v1/companies/{company_id}/invoicing/buyers` | 可选 `pricing_date`，按历史票数降序返回 `buyers[]`，税号缺失或冲突时为 null |
| `GET /api/v1/companies/{company_id}/invoicing/tax-code-recommendations` | 必传 `key`，可选 `pricing_date`。`recommendations[]` 按 `source_tier` 1/2/3 去重，仅含层级、`tax_code, official_short_cat, tax_rate`。点选仅填草稿 |
| `POST /api/v1/companies/{company_id}/cost-analysis/v2/invoicing-package/preview` | 原单票 /1 不变。多票传 `{pricing_date, revision, source_revision, invoices, limit?, limit_basis?}`，revision 取台账 `stock_revision`。返回 `invoicehub.invoicing_task_package/2`、`invoices[], totals, blocks, warnings, blocked, can_reserve, reservation_preview, package_hash` |
| `POST /api/v1/companies/{company_id}/cost-analysis/v2/invoicing-package/export-template` | 多票传 `{request, package_hash, confirm:true, template_base64}`，request 是原预览请求。重算一致且通过门禁才填 `pt:20260401` 空表并读回，响应 XLSX。导出不占位 |
| `POST /api/v1/companies/{company_id}/cost-analysis/v2/pending-batches` | 独立确认 `{request, package_hash, confirm:true}`，同包重放 `changed=false`。先展示预览中的逐品目 `base/increment/target` |
| `GET /api/v1/companies/{company_id}/cost-analysis/v2/pending-batches` | `batches[]` 含流水号、日期、购方、逐品目数量和 pending / partial / reconciled / cancelled / needs_review。取响应顶层 `revision, source_revision` 用于撤销 |
| `POST /api/v1/companies/{company_id}/cost-analysis/v2/pending-batches/cancel` | 传 `{package_hash, revision, source_revision, confirm:true}`，仅撤销 pending 或 partial 中未核销部分，保留记录 |

每个 `invoices[]` 元素沿用单票字段，日期只放顶层。明确 `buyer_name, invoice_type, price_mode, available_credit, credit_basis, lines`，全批共用可用额度。每行传 `key, tax_code, quantity, unit_price` 和应税 `tax_rate`。数量、单价等用十进制字符串，最多 8 位小数。可按 `total_with_tax`（默认）或 `amount_without_tax` 的 `limit` 拆分。最多 500 条商品行、拆后 100 张票。未提供流水号时按日期与顺序生成。`below_cost/below_latest` 是折后除税价提醒，跨单位只提示人工折算，全包不可占位。

别名复用下方档案 preview/PUT，`items[key].search_alias` 最长 80 字，空串清除，省略保留。明细保留已排除行并标 `excluded`，参考与汇总遵守既有品目和来源票排除。详见[计算口径](DATA_AND_ALGORITHMS.md#cost-wave1-data)。

<a id="invoice-draft-flow"></a>

## 2026-12-13 本地公司开票计划与确认回采

2026-12-14 独立前端分支从 `/bookkeeping?workflow=invoicing` 进入通道 B（已合流 N2）；2026-12-15 在 `codex/v1.2-closure` 增补 `DraftPlan.vue` 读取本公司 `GET /api/v1/companies/{company_id}/etax/state` 的 `snapshots.credit_quota` 只读参考（重载前清空旧值、卸载递增轮次防晚到覆写、与计划开票日非同月标 `.overview-notice--warn`「非本期，仅参考」、遇 `ETAX_RECOVERY_REQUIRED` 给独立提示，不自动填表也不进 `PlanRequest`），以及 `DraftDesk.vue` 在写入/确认解锁后自动刷新 `GET .../invoicing/storage` 容量条并区分 `warning` 与 `blocked`（`role="alert"`）及不可自动分卷文件说明。公司及目录映射决定组件身份。购方与编码推荐只填入待核准表单。计划预演后逐项核对补充，正式开具由人工处理。核对通过的 actual 仅在当前组件保留，重新打开计划须重新录入或粘贴实际字段。422 展示服务端首项错误，禁止用预期值代填读回。确认后跳转成本分析时通知同公司缓存刷新。

五个写操作遇冲突、超时或不完整响应时锁定，只 GET 档案或无筛选列表与原哈希详情。读回失败不解锁。首次建计划时列表无该哈希且详情 404，提示未查到并要求人工核对。切回公司仍先处理未决操作，页面刷新后从列表恢复。

以下接口由 [invoicing.py](../../src/invoice_hub/api/routes/invoicing.py) 注册。仅供本地公司，服务器绑定返回 409。请求使用同源 JSON，最大 2 MiB，禁止重复键。预览和查询不落盘。没有自动开具、提交、作废、访问电税或 MCP 写工具。

| 方法及路径 | 使用方式 |
|---|---|
| `GET /api/v1/companies/{company_id}/invoicing/profile` | 返回 `revision`、按税号索引的 `buyers`、按 COST-08 行键索引的 `items`。空档案版本 0 |
| `POST /api/v1/companies/{company_id}/invoicing/profile/preview` | 传 `pricing_date, source_revision, profile_revision, buyers, items`，增量合并。展示 `previous` 和 `profile` 差异，取 `preview_hash` |
| `PUT /api/v1/companies/{company_id}/invoicing/profile` | 原请求加 `preview_hash` 和 `confirm: true`。用户可永久改码，变更时重填编码、官方简称和税率。旧计划不能继续使用 |
| `POST /api/v1/companies/{company_id}/invoicing/draft/plan/preview` | 从 COST-08 选行接下例请求，服务器复核公司身份、可开量、档案、额度和单票规则，返回 `plan` 与 `plan_hash` |
| `POST /api/v1/companies/{company_id}/invoicing/draft/plan` | 版本 0。附 `request`（原预览输入）和 `confirm: true`。展示全部 `plan.supplements`，非空时须另传 `confirm_supplements: true`。成功为 `planned` |
| `POST /api/v1/companies/{company_id}/invoicing/draft/verify` | 版本 1。附 `actual`，只读回实际字段，预期值取已保存计划。通过后为 `verified`，停止并交由人处理 |
| `POST /api/v1/companies/{company_id}/invoicing/draft/stage` | 版本 2。人工开具后传 `issued: {invoice_number, invoice_date, actual}`。20 位票号、计划同日，再验逐行数据，返回 `staged`、`stage_hash`、含税单价。此时未写 COST-08 |
| `POST /api/v1/companies/{company_id}/invoicing/draft/confirm` | 版本 3。用户核对后传 `stage_hash` 和 `confirm: true`。一次写入核对数量和回执，状态为 `confirmed`（版本 4）。实票入库后由 COST-08 核对 |
| `GET /api/v1/companies/{company_id}/invoicing/draft/plans` | 返回 `{ok, company_id, plans: []}`。可选单个 `status` 为 `planned`、`verified`、`staged`、`confirmed`，空值、重复或非法值返回 422。按日期、计划哈希降序，响应 `Cache-Control: private, no-store` |
| `GET /api/v1/companies/{company_id}/invoicing/draft/plans/{plan_hash}` | 按公司与计划取状态、版本、计划、暂存、回执。未知结果先查询，不自动重发。404 未找到，409 冲突需重读，422 输入或读回不符 |
| `GET /api/v1/companies/{company_id}/invoicing/storage` | 只读返回 `开票核准档案.json`、`开票草稿暂存.json`、`成本开票预估.json` 的 `used_bytes`、`limit_bytes`、`ratio` 与 `level`（`normal` / ≥80% `warning` / ≥100% `blocked`），附 `max_level` 与 `draft_volume_count`，不创建、不清理文件；遇符号链接、junction 或非普通状态文件 fail-closed 拒读 |

四次推进均带 `plan_hash` 与当前 `draft_revision`。这与 COST-08 的 `revision`、`source_revision` 和档案版本分别校验。完全相同的重放返回当前状态及 `changed=false`，不得用旧版本替换已有结果。

`开票草稿暂存.json` 仍受 2 MiB 上限。下一次写入将使活动文件超过上限时，先在内存中预检裁剪后活动状态 ≤2 MiB 并预规划分卷方案，确认无误后再按绑定根目录 `expected_identity` 与 junction 校验创建 `开票草稿暂存.历史/`，把已确认终态记录（限定 `draft_revision == 3` 且 COST-08 回执的 `stage_hash` 一致）写入 `卷-NNNN.json`（正则 `\d{4,}`，每卷 ≤2 MiB，`revision` 为卷内 `draft_revision` 之和）并逐卷读回校验（任一步失败仅回滚本次新建卷，活动文件保持原样），随后原子替换活动文件并重算活动 `revision`；新计划仍写入活动文件。读取列表/详情时合并活动与各卷（历史卷拒绝非终态记录，且校验活动与历史同 `plan_hash` 内容完全一致），写前同样跨卷查重票号与摘要，确保旧回执可读且不可重号。`GET .../invoicing/storage` 的容量只读展示在单票草稿工作台（≥80% 预警，100% 阻断）。

刷新或断线先查列表，再按原哈希查详情。摘要含 `plan_hash, status, draft_revision, pricing_date, buyer_tax_id, buyer_name, invoice_type, price_mode, line_count, totals, stage_hash, invoice_number, confirmed`，暂存前票号和暂存哈希为 null。`confirmed` 取自 COST-08 回执，仅表示用户已确认回采。列表不重算计划、重放写入或推断实票入库。

同品目分批开票先核对每张回执的票号、品目和数量，再检查累计销项与预估。未核销时 `draft_confirmed=true` 阻止再开。对平后按剩余量再开，确认将预估改为实票量加本票量。仅实票行须先核对预估。购入 10、首票 2.5 对平后可开 7.5，再确认 3 后预估 5.5，余量 4.5，第二票入库对平前保留差异告警。

### 计划预览输入示例

以下仅为合成格式。公司、日期、版本和行键均取当前库存视图。税率用小数文本，购方和品目字段在档案齐全时省略，仅保留购方税号与品目行键。

```json
{
  "pricing_date":"2026-07-31", "revision":0, "source_revision":"sample",
  "invoice_type":"special", "price_mode":"tax_exclusive",
  "buyer_tax_id":"91320000000000001X", "buyer_name":"合成购方",
  "available_credit":"8000.00", "credit_basis":"total_with_tax",
  "lines":[{"key":"sample-key", "quantity":"2.5", "unit_price":"200",
            "tax_code":"1060201070000000000", "official_short_cat":"合成分类", "tax_rate":"0.13"}]
}
```

- 档案优先。仅本票改码时，在该行传 `override_tax_code: true` 与全套新编码、简称和税率，展示新旧值并单独复核。补充和改码均不更新档案。长期修改走档案预览和保存。
- `actual` 必含 `buyer_name, buyer_tax_id, invoice_type, price_mode, total_with_tax, lines`。每行仅收 `name, spec, unit, tax_code, tax_rate, quantity, unit_price, amount, tax_amount`。名称须完整包含两颗星且逐字相等。全部数值为十进制文本。实际报文见 [合成工作流测试](../../tests/test_invoicing_workflow.py)。
- 读回时单价、数量、行金额和价税合计的绝对差各不超过 `0.01`。已核准的逐行税额按 Decimal 精确相等，防止分差在行间抵消。暂存复用该检查，并要求实开数量完全相等、明细含税合计严格等于回采总额。
- 当前范围为企业购方、应税蓝字、单票 1–500 行。人工核准值不等同于官方编码树校验。未实现优惠、折扣、特殊业务或自然人购方的本流程回采，原 AUTO-05 模板能力保持独立。

## 2026-12-13 开票草稿选行预览（BE-P4-05）

`POST /api/v1/companies/{company_id}/invoicing/draft/preview` 只读。先取同公司的 `cost-analysis/v2/stock-invoicing`，原样传回两个版本和日期。下例为合成占位值。

```json
{"revision":3,"source_revision":"sample","pricing_date":"2026-12-01","selections":[{"key":"goods-1","quantity":"2.50"}]}
```

- 有 Origin 时要求同源。沿用 COST-08 请求体上限 2 MiB，拒绝重复 JSON 键。仅接受上述字段，1–500 行，数量用十进制文本或整数。工作线程按日期重读 `company_views` 的 COST-08 视图，逐行绑定，不信任客户端品名、单价、购方或编码。
- 200 返回 `ok=true`、`stage=selection_preview`、公司、日期、双版本和有序 `lines`（`source_key/item_name/spec/unit/quantity/available_quantity`）。`missing_fields` 列出 `buyer/tax_code/official_short_cat`，不产生计划、文件或开具动作。保留 AUTO-05 单票预检与模板导出独立入口。
- 403 拒绝跨源，415 拒绝缺失或非 `application/json` 的媒体类型，413 拒绝超限，422 拒绝输入、状态或数量错误。409 `COST_V2_CONFLICT` 要求重新读取并重新选行，禁止沿用旧版本自动重试。公司访问失败沿用公司注册表错误。

<a id="agent-ui"></a>

## 2026-12-09 自动化子栏目导航、15 项设置注册表与 Agent/MCP 管理前端（N1-1 / N1-2）

- **「自动化」下拉分栏与路由契约（`AUTO-01`）**：
  - 左侧模块栏保留 `ModuleId = "bookkeeping"` 与 `/bookkeeping` 路由不变，显示标签升级为「自动化」并提供 `Teleport` 至 `body` 的 5 项工作流下拉菜单（`bookkeeping` 凭证生成〔默认〕、`invoicing` 自动化开票、`etax-readonly` 电税只读取数与对账、`tax` 税务测算与政策知识库、`extensions` 可扩展自动化槽位），以 `/bookkeeping?workflow=<id>` 切换且保留 `?no_skin=1`；默认 `/bookkeeping` 保持 6 做账页签与公司级 `v-show` 缓存零回退。
- **设置中心声明式注册表与 `#agent` 消费流程**：
  - `frontend/src/settingsRegistry.ts` 驱动 4 组 15 项分类、关键词筛选和键盘导航。[Agent 与 MCP](../SETTINGS_ARCHITECTURE_DESIGN.md#sections)由 `SettingsAgentPanel.vue` 经 `stores/agents.ts` 使用[管理接口](#agent-gateway)。配对不回显令牌，规则与吊销发生 409 时重载，适配器处于 `recovery_required` 或 `pending` 时禁写。联调工作树另接[三个预制任务接口](#agent-presets)。
- **SSE 实时全局询问卡片与分页活动审计**：
  - 税务页与全局弹窗共用 Pinia 队列。提交前锁定请求，核对回执的 `request_id` 和 `choice`，回执异常只查询原请求。有效列表移除该请求后释放锁。
  - `App.vue` 在单一 `/api/v1/events/stream` 上新增监听 `agent.prompt_requested`、`agent.prompt_resolved` 与 `agent.session_*/tool_called`：收到待审批事件时立即拉取 `GET /api/v1/agents/approvals` 唤醒 `AgentApprovalModal.vue`（普通 L0 授权提供 `once/session/hour/always/deny` 五选一与 10 分钟倒计时；税务提案提供纯文本预览与 `approve/deny`，零 `v-html`；未知网络失败锁定按钮并仅执行只读 `GET /api/v1/agents/approvals/{request_id}` 核验，绝不自动重发 POST）；`AgentActivityModal.vue` 消费 `GET /api/v1/agents/activity?limit=50&before_seq=...` 按游标加载更早审计记录。

## 2026-12-08 Wave 4：原生 Vue 模块、项目别名移除与经典首页标签/批量项目接口

- **项目重命名历史与别名移除**（`api/routes/companies.py` → `services/company_views.py` → `services/company_projects.py`）：
  | 方法与路径 | 契约 |
  |---|---|
  | `POST /api/v1/companies/{company_id}/projects/aliases/remove` | 请求体 `{from_name, revision}`；按 CAS 校验公司根目录 `项目归属.json` 的 `revision`（版本冲突返回 `409`，缺失别名返回 `404`），移除一条单跳别名映射并追加 `remove_alias` 历史条目，不修改已有 `invoices` 人工覆盖或源发票文件，返回最新 `revision`、`aliases` 与 `rename_history`。 |
  - 联动返回：`GET /api/v1/companies/{company_id}/projects` 与 `POST /api/v1/companies/{company_id}/projects/rename` 同步返回 `rename_history`（及 `aliases`）；`CompanyProjects.vue` 新增「重命名历史与映射」弹窗（`WsModal`）展示映射并支持一键移除与重命名历史溯源。

- **经典首页发票列表标签筛选与上下文元数据**（`api/routes/invoices.py` → `services/company_views.py::active_project_fields`）：
  - `GET /api/v1/invoices` 新增可选查询参数 `tag: str = Query("")`：支持按精确标签 ID 或 `"__untagged__"` 过滤（在附加公司项目与标签后、分页前过滤，保持 `filtered_total` 与分页一致）。
  - 返回载荷在活动公司可用时附加 `tag_definitions` 与 `active_company`（`{id, name, assignments_revision, tags_revision, project_names}`），供经典首页（`/`）复用既有的 `PUT /api/v1/companies/{company_id}/invoice-tags`（`{revision, changes}`）与 `PUT /api/v1/companies/{company_id}/projects/assignments` 写入受保护人工字段。

- **原生 Vue 模块迁移与工作区装饰皮肤恢复**：
  - `WorkspaceModule.vue` 将 `ocr`（`WorkspaceOcr.vue`）、`consistency`（`WorkspaceConsistency.vue`）、`documents`（`WorkspaceDocuments.vue`，保留 `sessionStorage` 批量入库草稿交接与校验/跳过/覆盖副本/导出流）及 `bookkeeping` 的 `mapping`（`BookkeepingMapping.vue`）/ `setup`（`BookkeepingSetup.vue`）切换为原生 Vue 3 组件直接消费对应 `/api/v1/*` 接口，成本模块亦已移除工作区 iframe。
  - `api/workspace.py` 将 `WORKSPACE_ISOLATED_SKINS` 置为 `frozenset()`（保留集中配置开关与 `?no_skin=1` 恢复能力），恢复 `ink-pulse` 与 `animal-island` 在 `/workspace` 下的完整接入与 `/skins?workspace_embed=1` 入口。

## 2026-12-07 应用内通知红点、回收站安全撤销与全目录刷新/监控自动启动接口

- **应用内通知中心与图标未读红点**（`api/routes/notifications.py` → `app.state.notifications`，写端点经 `_require_same_origin_write`）：
  | 方法与路径 | 契约 |
  |---|---|
  | `GET /api/v1/notifications` | 读取 SQLite 最近通知（上限 200 条），返回 `{ok, unread_count, items[]}`；不触发本机气泡子进程。 |
  | `POST /api/v1/notifications/read` | 请求体 `{ids?: int[], all?: bool}`；批量或全量标记已读并返回最新 `unread_count`，若在 Tauri 桌面模式下驱动 `HostRpcCommand.SET_NOTIFICATION_BADGE`。 |
  | `DELETE /api/v1/notifications` | 清空应用内通知并将 `unread_count` 置 `0`，同步隐藏 Tauri 窗口/托盘红点与网页 favicon 红点。 |
  - 实时通道：文件变化由 `MonitorState.notify_invoice_change()` 写入通知表并追加 `notification.created` SSE 事件；桌面宿主 `set_notification_badge(count)` 按 `0` 隐藏、`1..99` 显示两位红圈数字、`>99` 显示 `99+`。

- **原生回收站与撤销还原接口**（仅接受先前合法删除返回的 `job_id` / `trash_id` 凭据，禁止客户端传入任意系统路径；内部回收位置 `trashed_path` 与 `folder-trash/*.json` 回执绝不返回给 HTTP 响应）：
  | 方法与路径 | 契约 |
  |---|---|
  | `POST /api/v1/invoices/trash-jobs/{job_id}/restore` | 将已确认移入回收站的勾选发票按原记录路径执行无覆盖/防链接恢复并触发投影状态刷新，返回 `{state: "restored", restored_count, restorable: false}`。 |
  | `POST /api/v1/companies/{company_id}/directories/{key}/files/trash/{job_id}/restore` | 恢复工作区目录回收站任务移除的文件；目标路径已被占用或存在符号链接时拒绝恢复。 |
  | `POST /api/v1/companies/{company_id}/folders/trash/{trash_id}/restore` | 从 `runtime/.../folder-trash/<trash_id>.json` 回执恢复已删除公司子目录，若原删除同时解除了目录绑定则按原角色安全重注册。 |
  | `POST /api/v1/companies/trash/{trash_id}/restore` | 恢复整公司回收目录并在必要时恢复其公司登记记录（严格拒绝覆盖非空目录或符号链接）。 |

- **全目录「增量更新 / 重新汇总」与监控自动启动**：
  - `POST /api/v1/companies/{company_id}/directories/{key}/refresh-data` 与 `POST /api/v1/bridge/rebuild` 均接受 `{mode: "incremental" | "full"}`（缺省兼容各自原有默认行为），统一覆盖活动监控目录、非监控本机目录与已绑定服务器发票目录的增量刷新和全量重算。
  - `POST /api/v1/settings` 切换 `watch_dir` 时支持 `{start_monitor: true}` 在停止旧目录后自动拉起新监控目录；`api/main.py` 默认传 `auto_start_monitor=True` 使服务就绪后自动激活监控守护进程，而 `create_app()` 测试工厂默认保持 `False` 隔离并发单测。

<a id="agent-events-activity"></a>

## 2026-12-08 MCP 资源订阅与活动审计（BE-P4-02）

| 入口 | 契约 |
|---|---|
| `invoicehub.wait_for_events` | 使用必填 `target_id`、`after_seq`，可选 `types` 与 `timeout_seconds`（默认 30、范围 0–60）。空类型列表使用全部允许类型。返回 `events`、`next_seq`、`timed_out`。非空结果以最后返回事件的 `seq` 续读，空结果保持客户端游标。结果数服从策略 `max_rows`。 |
| `invoicehub://events` | MCP `resources/list/read/subscribe/unsubscribe`。`read` 返回最近一条允许事件的头部。`subscribe` 从批准时的库尾开始，`notifications/resources/updated` 仅带 URI，客户端可用 `wait_for_events` 补读。每条 stdio 会话最多一个订阅。 |
| `GET /api/v1/agents/activity` | 本机管理 API，`private, no-store`。`limit` 1–200，默认 50。`before_seq` 为独占上界。返回 `{items,next_before_seq}`，结束时游标为空。 |

工具与订阅走 `events` 模块的配对与规则。事件头是 `seq/event_type/ts`，`summary_only` 返回批次计数及游标/超时标记。`denied_fields` 适用于返回结构，屏蔽事件头时拒绝资源订阅。目录级事件只接受空 `company_id` 和 `period`。吊销或关闭唤醒等待。同一订阅在活动目录变化、策略 revision 或有效规则变化时结束，须重新订阅。订阅使用独立 IPC 会话，通知与 RPC 响应逐帧序列化。

SQLite 审计类型为 `agent.session_opened/closed`、`agent.tool_called`、`agent.prompt_requested/resolved`。参数摘要只保留已验证的字段名。支持包保留审计事件的 `seq/event_type/ts`，清空载荷、任务 ID 和错误。

<a id="agent-gateway"></a>

## 2026-12-07 本机 Agent 网关与管理（BE-P4-01）

`app.state.agent_gateway` 由 lifespan 启停，MCP/单次 CLI → 私有 socket/Named Pipe → 令牌会话 → 严格 Schema/target/公司/期间/策略 → 同一领域服务 → 独立返回过滤。不开 TCP，不复用 HTTP Origin 作为 Agent 身份。HTTP 管理路径均 `private, no-store`，POST 先做同源、JSON 与 128 KiB 边界校验。

| 管理接口 | 契约 |
|---|---|
| `GET /api/v1/agents` | 网关状态、revision、已配对元数据和规则，不返回令牌及其哈希。 |
| `POST /api/v1/agents/preview` | `{action: pair\|rules\|revoke, args}` 零写 preview，返回 args/revision/preview_hash。 |
| `POST /api/v1/agents/apply` | 提交完整 rules/revoke preview；pair 必须经一次性确认码。双锁 CAS 冲突 409。 |
| `POST /api/v1/agents/pairings` | 提交 pair preview，生成 300 秒一次性 pair_code；未确认不发令牌。 |
| `POST /api/v1/agents/pairings/confirm` | `{pair_code}` 单次消费，在双锁内重新验证 preview 并发布私有令牌。 |
| `POST /api/v1/agents/{agent_id}/simulate` | 精确传 target_id/company_id/period/module/detail_level，使用同一策略函数；不执行工具。 |
| `GET /api/v1/agents/approvals` | 当前等待任务，不含调用原始参数或返回业务数据。 |
| `GET /api/v1/agents/approvals/{request_id}` | 已持久化授权回执；超时/未知结果只查该 ID，不重提。 |
| `POST /api/v1/agents/approvals/{request_id}/resolve` | 普通授权接受 `{choice: once\|session\|hour\|always\|deny}`；税务提案只接受 `{choice: approve\|deny}`。均绑定既有 request ID，拒绝过期/已解决任务；税务批准时重核策略 revision、TargetProfile 与提案法规快照。 |
| 税务 MCP 工具 | stdio 工具目录新增法规搜索/全文、公司税务画像、测算解释、全局笔记读取与 `propose_tax_insight` / `propose_tax_note`。提案仅创建待审批任务；可从[全局审批或知识库卡片](#agent-ui)预览并批准或拒绝。批准请求先将任务标记 `proposal_approving`，再复核并写入；未知响应查询同一任务，不重发；拒绝/超时不写入。任务提交回执若在数据提交后丢失，重启按同 ID 收据恢复 `proposal_saved`；目标存储无收据则以 `approval_interrupted` 终结，不重试写入。 |
| `GET /api/v1/agents/adapters` | 三客户端配置文件存在性、条目匹配与事务状态。参见[配置更新](#agent-update)。 |
| `POST /api/v1/agents/adapters/preview` | 操作可选 `install`、`remove`、`refresh`，随 `source` 和 `install_skill` 提交。零写差异预演，核对配置与 Skill 哈希。 |
| `POST /api/v1/agents/adapters/apply` | 完整 preview；双锁、lstat、CAS、时间戳备份与事务意图后安全修改，结果含重启客户端提示。 |

基础、事件和税务工具共用 `target_id`（必填）、`company_id` 和 `period`（默认空）、`detail_level`（默认 redacted），拒绝额外字段。`period=YYYY-MM` 适用于 `list_invoices` 和 `get_company_tax_profile`，`explain_tax_estimate` 必填月份。四个[预制任务](#agent-presets)使用单独参数，由网关注入当前配对目录。`get_task` 核对目标范围，授权任务另核对 agent_id。过滤规则见[输出视图](DATA_AND_ALGORITHMS.md#agent-data)。

| `invoicehub.` 工具 | 复用服务 / HTTP |
|---|---|
| `health` | `state.health` / `/api/v1/health` |
| `list_invoices` | `invoices.list_invoices` + `company_views.active_project_fields` / `/api/v1/invoices`，分页 ≤200 |
| `invoice_detail` | `invoices.invoice_detail` / `/api/v1/invoices/{invoice_key}` |
| `selection_summary` | `selection.invoice_selection_summary` / `/api/v1/invoices/selection-summary`，会话内反解路径代号 |
| `cost_view` | `costs.cost_view` / `/api/v1/cost-analysis/view`，details/project/reference/checks |
| `consistency_report` | `invoices.consistency_report` / `/api/v1/consistency-report` |
| `document_preview` | `documents.document_inbound_preview` / `/api/v1/documents/inbound/preview`，或 outbound 同路径 |
| `business_dossier` | `dossier.business_dossier` / `/api/v1/business-dossier` |
| `bookkeeping_state` | `bookkeeping.bookkeeping_state` / `/api/v1/bookkeeping/state` |
| `vouchers` | `bookkeeping.bookkeeping_vouchers` / `/api/v1/bookkeeping/vouchers` |
| `accounts` | `bookkeeping.bookkeeping_accounts` / `/api/v1/bookkeeping/accounts`，limit ≤200 |
| `mapping_rules_preview` | `bookkeeping.preview_mapping_rule` / `/api/v1/bookkeeping/mapping-rules/preview`，candidate 只预览 |
| `bridge_status` | `monitor.bridge_status` / `/api/v1/bridge/status`，不启停 daemon |
| `get_task` | `state.get_task` / `/api/v1/tasks/{task_id}` |

`invoicehub mcp --source workbuddy|codex|claude` 按 [MCP stdio 规范](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) 使用 UTF-8 换行 JSON-RPC 2.0，协议协商支持 2025-11-25 / 2025-06-18 / 2024-11-05；initialize 的 clientInfo 不能替代配对身份。`invoicehub agent call <tool> --json <object>` 走同一网关，`--runtime-dir` 可显式绑定运行态；未传时使用同一 INVOICE_HUB_ROOT/INVOICE_HUB_CONFIG 解析规则，不受 cwd 影响。随包命令也可用 `python scripts/tools/invoicehub.py`。

工具错误为 `{ok:false,error:{code,request_id}}`：AGENT_NOT_PAIRED、SCOPE_DENIED、APPROVAL_DENIED、APPROVAL_TIMEOUT、HUB_ACCESS_DENIED、HUB_NOT_RUNNING；另有 STALE_REVISION、INVALID_ARGUMENTS、AGENT_LIMIT_EXCEEDED、AGENT_BUSY、REDACTION_BLOCKED、RESPONSE_TOO_LARGE、NOT_FOUND、SERVICE_UNAVAILABLE。管理坏设置为 AGENT_SETTINGS_CORRUPT；适配器冲突/坏配置/失败/待恢复分别用 ADAPTER_ENTRY_CONFLICT / ADAPTER_CONFIG_INVALID / ADAPTER_WRITE_FAILED / ADAPTER_RECOVERY_REQUIRED。错误不包含服务原始异常、私有路径或票面。私有通道连接遇到 PermissionError 返回 HUB_ACCESS_DENIED，端点缺失或拒接仍为 HUB_NOT_RUNNING。CLI 不拉起应用、不自动重试；支持包不枚举 Agent 私有目录。管理与审批界面见[Vue 设置与全局询问](#agent-ui)（税务知识库内嵌 `TaxProposalApprovals.vue`）。

<a id="tax-kb-api"></a>

## 2026-12-08 税务公开知识库免登录三源适配与 K1.5 全局解读笔记接口（TAX-01 / W0-4）

服务挂在 `app.state.tax_kb`，不进 `AppState`；全部 `/api/v1/tax-kb/` 响应 `Cache-Control: private, no-store`。错误统一为 `detail={code,message,...}`。

| 接口 | 语义 |
|---|---|
| `GET /api/v1/tax-kb/status` | 运行模式 `online_first` / `offline_only`、`online_search_configured`、`fgk_search_enabled`、`znhd_search_enabled`、`znhd_province_count`（36）、`calendar_enabled`、8 个白名单源最近状态、`cache` 占用与 `notes`（`count`/`stale_count`/`corrupt_count`/`path_hint`）汇总及设置；可选 `region_code` 选择节点，响应含所选地区、节点域名、`last_checked_at`、最近成功时间及错误。仅开启联网并显式 `probe=true` 时探测，优先核验选定节点地区树。 |
| `GET /api/v1/tax-kb/catalog` | `source_id=chinatax_znhd` 或 `chinatax_12366_guide`，可选 `region_code`。默认 `scope=local` 只查近期目录，显式 `online` 才能按需拉取。返回 `mode` 及 `items[{id,parent_id,label,group,category}]`。无近期目录且禁用联网返回 503 `TAX_KB_OFFLINE_UNCACHED`。 |
| `GET /api/v1/tax-kb/documents` | `q≤100`、`scope=online\|local\|auto`、`source_id`（`chinatax_znhd` / `chinatax_12366_guide` / `chinatax_12366_law`）、统一知识库 `category=180…184`、可选 `topic_id` 以及权威、地区、税种、效力、分页筛选。`online` 只显示当前官方候选，缓存仅补候选详情，失败显示 `online_unavailable`。`local` 只读本机，`auto` 保留兼容的合并和降级行为。排序参数 `sort_by` 支持发布升/降、生效降序、相关、权威与钉选缓存优先，非法值返回 422 `TAX_KB_FILTER_INVALID`。日期空值后置。显式 `browse=true` 仅允许空关键词联网浏览所选栏目或指南目录。目录 ID 必须来自当前站点未过期的目录，主源同时核对栏目。切源不触发空词浏览。排序范围 `sort_scope=page` 指当前官网页，`results` 指保留来源顺序或对本次候选排序。单源 `online` 按 `page/page_size` 只请求目标页，返回 `official_total` 和 `total` 为官网总条数，`items` 为本页去重、核验后的可读结果。未提供总数时 `official_total=null`，只显示可识别首页。错页或总数矛盾返回 `online_unavailable / TAX_KB_PAGE_MISMATCH`。综合与本地先去重排序再分页。未指定来源的显式联网检索通过 `notice` 说明只显示部分候选，包括零条时。响应含 `effective_from` 与白名单核对的 `official_url`。官方检索快照沿用 30 分钟 TTL，入站和出站执行防 PII 校验。 |
| `GET /api/v1/tax-kb/documents/{doc_id}` | `doc_id` 为外部键 SHA-256 前 24 位，只接受缓存、检索候选或经 `referrer` 指定的官方父文档中已核对的引文 id（含 `fgk.chinatax.gov.cn` 与 `znhd` `:8443` 文档，前者提取 `<meta name="ArticleTitle">` 与 `<div class="arc_cont">` 纯净正文，后者映射 `getAnnotationById` 答复依据关系）。新鲜缓存 `mode=cache`；过期按需刷新，联网失败返回旧全文标 `stale:true`、`mode=offline_cache`；未缓存且离线 → 503 `TAX_KB_OFFLINE_UNCACHED`；未知 id → 404。使用 `scope=local` 读取过期缓存时标 `stale:true` 且跳过上游刷新。12366 指南从 `.articlecon` 提取正文。税法查询通过 `POST /sscx/toDetail` 校验编号、类型后读取 `ZLCLJNR`。统一库保留含栏目的 `raw_url` 作本地键，文档和关联入口另发 `official_url` 指向 `/znhdzsknsrd/detail?id=…`。表证单书 `flag=5` 浏览器走 `/sscx/bzdsDetail`。原文支持 `validity_label`、`validity_note`、`region_label` 和 `attachments[{name,size_bytes,url}]`，清单读取失败时标记 `attachments_unavailable`，不下载附件。笔记已缓存引用、修订及关联文件另含 `official_url`。 |
| `GET /api/v1/tax-kb/calendar` | 查询 12366 免登录月度办税日历（`month=YYYY-MM`、`region_code`，地市码经 `resolve_province_for_region` 映射至 36 省 9 位官方 `ssjg` 编码并返 `region_label`），结果按当月截止征期优先于跨年常年事项排序，30 分钟 TTL 缓存；空列表诚实返回 `status="unannounced"` 与提醒文案（绝不视作无需申报）；离线/不可达返回 `status="offline"`。 |
| `GET /api/v1/tax-kb/companies/{company_id}/matches` | 只在本机缓存中匹配并附 `match_reasons`：纳税人身份标签 + 可选 `region_code` 的精确地区码、本省 `XX0000` 与全国 `000000` 范围 + 可选 `accounting_standard_label` / `industry` 的文档标签字面命中；未知维度列入 `unavailable_dimensions`（税费种认定仍未知）；不联网。 |
| `PUT /api/v1/tax-kb/cache/settings` | `{revision, cache_budget_mib 16–256, online_enabled, default_region_code}`；revision 不符 409 `TAX_KB_REVISION_CONFLICT`；新上限低于钉选占用 409 `TAX_KB_BUDGET_BELOW_PINNED`；调小立即回收未钉选项。 |
| `POST /api/v1/tax-kb/documents/{doc_id}/pin` | `{pinned: bool}`；钉选总量将超上限 409 `TAX_KB_PIN_BUDGET`；未缓存 404。 |
| `POST /api/v1/tax-kb/cache/clear` | `{keep_pinned: bool=true}`；同时清空搜索 TTL 与候选登记，**绝不删除** `notes/*.md` 全局解读笔记。 |
| `POST /api/v1/tax-kb/seed/import` | `{schema:"invoicehub.tax_kb.seed/1", sha256, documents[]}`，SHA-256 覆盖规范化 `documents` JSON；只收白名单原文链接、A/B 级；超上限 413 `TAX_KB_SEED_OVER_BUDGET`；任一条无效则整包不导入。请求体上限 16 MiB。 |
| `PUT /api/v1/tax-kb/documents/{doc_id}/insight` | 保存/更新单篇三层导读卡，强校验 `action_steps[].clause_ref` 逐字存在于原文（422 `TAX_KB_CLAUSE_REF_MISSING`）与零公司 PII（422 `TAX_KB_QUERY_PII`），支持 `pin_document=true` 联动钉选原文。 |
| `GET /api/v1/tax-kb/notes` | 分页检索全局 `.md` 解读笔记（`q`、`doc_id`、`tax_tag`、`review_status`、`stale_only`、`page`、`page_size≤100`），实时返回 `stale_refs` 与 `stale_count`。 |
| `GET /api/v1/tax-kb/notes/{note_id}` | 读取单篇全局解读笔记全文、YAML Frontmatter 元数据、关联法规实时状态与 `stale_refs` 告警；拒绝符号链接与路径越界。 |
| `POST /api/v1/tax-kb/notes` | 新建或粘贴外部 Agent 生成的全局 `.md` 解读笔记（支持结构化字段或 `raw_markdown`），强制零公司 PII 校验（422）与 `pin_related_docs` 联动钉选；重复 `note_id` 返 409。 |
| `PUT /api/v1/tax-kb/notes/{note_id}` | 更新笔记内容或切换 `ai_draft` ↔ `human_reviewed` 复核态，校验 `revision` 乐观锁（409 `TAX_KB_NOTE_REVISION_CONFLICT`），拒覆写已损坏文件。 |
| `DELETE /api/v1/tax-kb/notes/{note_id}` | 移除指定全局笔记，支持可选 `?revision=` CAS 乐观锁（不符返 409 `TAX_KB_NOTE_REVISION_CONFLICT`）；macOS/Windows 优先进系统回收站，受限无回收站环境仅安全删除 `notes/` 内 verified 文件，不触碰源发票与缓存库。 |
| `GET /api/v1/companies/{company_id}/tax-kb/notes` | 公司级解读笔记（`<公司资料夹>/税务解读笔记/*.md`），查询参数同全局列表；与全局 `notes/` 物理隔离，清缓存不删除；空串 `company_id` 拒为 404，读前先于 `exists()` 检查悬空及祖先符号链接。 |
| `GET /api/v1/companies/{company_id}/tax-kb/notes/{note_id}` | 读取本公司笔记全文、`stale_refs` 与元数据；跨公司返回 404，路径越界、悬空或祖先符号链接拒绝。 |
| `POST /api/v1/companies/{company_id}/tax-kb/notes` | 在本公司资料夹新建/粘贴笔记（按目录共享 `RLock` 并发互斥）；经 `company_views.require_local_source` 拦截只读服务器来源（`409 TAX_KB_COMPANY_SOURCE_READONLY`），仅在笔记成功落盘后再执行全局 `pin_related_docs`；可含本公司名称与税号，全局零 PII 校验不放宽。 |
| `PUT /api/v1/companies/{company_id}/tax-kb/notes/{note_id}` | 更新公司级笔记（同目录共享 `RLock` + 只读来源 409 拦截 + 写后延迟 pin），校验 `revision`（409 `TAX_KB_NOTE_REVISION_CONFLICT`）。 |
| `DELETE /api/v1/companies/{company_id}/tax-kb/notes/{note_id}` | 移除本公司笔记，支持可选 `?revision=` CAS 与只读来源 409 拦截；**禁止回收站失败后降级永久 `unlink()`**（不可用时返 `409 TAX_KB_NOTE_TRASH_UNAVAILABLE`），不影响其它公司或全局笔记。 |

常用词由 `TaxKnowledgeBase` 的“+”管理，点击词条才复用现有检索请求。查询和设置使用 `TAX_KB_QUERY_REGIONS`。旧默认地区不可选时明示改用总局查询，保存其他设置仍传原地区。复制全文不会发起 MCP 调用，精简模式提示收件端使用同一实例。连接复用不改变 API、检索快照或失败重试语义。

`api/routes/tax_kb.py` 共注册 21 条路由（16 条全局 + 5 条公司级笔记）。写端点经 `_require_same_origin_write`（跨源 403），非 JSON 415、超限 413、JSON 重复键 400（`TAX_KB_BODY_INVALID`）。联网只发生在用户检索、浏览栏目或目录、打开原文或引文、查办税日历或 `probe=true` 时，没有后台任务。前端 `frontend/src/api/client.ts` 与 `stores/taxKb.ts` 经起始页顶部 `<TaxFilingCalendarCard>`（位于 `.ws-start-welcome` 上方，离线时提供一键开启联网）、侧栏常驻「税务知识库 · 办税日历」按钮、`/workspace/tax-kb`、做账「税费 › 公开税法知识库 / 本公司政策候选」及设置 `#tax-kb`（新增免登录三源能力总览条）消费上述路由：默认进入统一税费知识库的 5 个官方栏目，另有综合、原文、问答、两个 12366 专项、日历与笔记标签。起始页与标签月历共用七列网格、300 ms 鼠标浮层和点击明细。知识库和设置只显示「联网查询 / 本地缓存」两态，结果支持六种排序及白名单官网链接。本地转联网不提交草稿，换序与切栏目沿用已提交词，失败清旧结果。专项不显示地区筛选，标签及效力仅本地可选。主源每页 10 条，12366 两专项每页 20 条。结果栏显示主源检索范围，多页时可直接输入页码。原文读取失败时通过当前文档 ID 取同条结果的 `official_url`，无核验链接不展示跳转。翻页时使用已提交词，失败保留重试和回到第一页，阅读返回定位原条目。13 地直达、江苏网页限制与其他地区隐藏规则见[官网核验](../TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md#tax-04-verification)。来源无法访问时日历允许刷新。正文与移动端分段按实际 A/B 级标记；阅读器右栏首屏置顶「AI / Agent 辅助解读（免配置即用）」3 步指引（默认勾选附带政策全文与回填模板）与「结构化导读与 12366」|「解读笔记（N）」双标签同屏对照、笔记 `[依据：...]` 点击定位原文，保持零 `v-html` 与 `https://` 外链白名单。

笔记页签在有公司上下文时提供「全局解读笔记 / 本公司资料夹笔记」显式作用域切换：前端所有笔记动作显式传递 `noteCompanyId`（不依赖全局单例串域）、切换作用域即递增请求轮次并清空旧列表、编辑弹窗打开时即快照 `draftCompanyId`（若起草期间作用域漂移则锁定保存防错写）、对只读服务器来源或缺失目录公司禁用新建/编辑/删除并给明示提示，且弹窗/卡片文案按当前域动态显示「本公司」或「全局」；公司级笔记可含本公司信息，全局笔记仍强制零 PII。

## 2026-12-03 「关于与更新」离线阅读接口、扩展外链白名单与支持包脱敏契约（WS-14）

- **纯本地只读关于与离线阅读接口**（`api/routes/settings.py` → `AboutService` → `about_documents.py`，全部严禁发起任何网络请求）：
  | 方法与路径 | 契约 |
  |---|---|
  | `GET /api/v1/about` | 保持 `links.website == "/website/"` 与既有 `product`/`package`/`build`/`update` 字段不变，新增 `developer: {name, url}` 及 `links.{website_online, developer, privacy, notices}`。 |
  | `GET /api/v1/about/release-notes` | 返回随包离线 `title`/`subtitle`/`version`/`tag`/`highlights[]` 与关联外链键，零网络 I/O、不读取工程 `CHANGELOG.md`。 |
  | `GET /api/v1/about/privacy` | 返回离线中文隐私声明 `title`/`updated_at`/`summary`/`sections[]`，涵盖本地优先主权、零遥测、按需 OCR 授权与诊断脱敏边界。 |
  | `GET /api/v1/about/acknowledgements` | 返回项目 `AGPL-3.0-or-later`、数据权 `data_sovereignty_notice`、核心栈摘要 `stack_summary`、分组开源依赖清单 `groups[]`（含 Tauri 2 / Rust / Python / Vue / OFDRW），以及税务工作台/知识库/行业财税图谱/新手成长的公开官方数据源 `public_data_sources[]` 与学习免责声明 `learning_disclaimer`。 |
  | `POST /api/v1/about/links/{link_key}` | 固定外链白名单扩展为 `github`、`changelog`、`releases`、`download`、`developer`、`website_online`、`privacy`、`notices`；仍拒绝相对路径（如 `website` 继续返回 HTTP 400）及非空 JSON 体或跨源请求。 |
- **支持包导出脱敏契约（`POST /api/v1/diagnostics/support-package`）**：
  - 导出支持包 `manifest.json` 新增 `redaction_applied: true`、`redaction_version: "1.0"`、`redacted_categories`（`paths`/`user_identity`/`company_names`/`tokens_and_secrets`/`contact_and_tax_ids`）与 `share_review_notice`（响应顶层同步返回 `share_review_notice`）；包内 `diagnostic_summary.{json,txt}`、`config_health.json`、`events_tail.json` 与 `logs/*.txt` 均经 `SupportPackageRedactor` 确定性遮盖。
  - 本机设置的 `GET /api/v1/diagnostics/summary` 与 `GET /api/v1/diagnostics/config-health` 保持真实本机路径不变，确保用户本机排障与对外分享职责分离。

## 2026-12-02 成本分析 V2「库存与开票」四态核销接口与合同价偏差契约（COST-08 / COST-05）

- **库存与开票四态核销路由**（`api/routes/costs.py` → `CompanyCostService.stock_invoicing`，全部线程池执行、写路由强制同源与 2 MiB 有界无重复键 JSON）：
  | 方法与路径 | 契约 |
  |---|---|
  | `GET /api/v1/companies/{company_id}/cost-analysis/v2/stock-invoicing` | 可选 `pricing_date=YYYY-MM-DD`（默认今天）；只读返回当前状态文件 `revision`、成本快照 `source_revision`、`estimates`、`acknowledged_diffs`、逐品目核销行 `items[]`（含购入、手填预估、销项实票、生效已开、剩余未开、数量差、`legacy_v1_invoiced_quantity`、状态枚举与中文标签、`highlight_danger`、`diff_fingerprint`、`alert_acknowledged`、`alert_pending`）、未确认异常列表 `unacknowledged_alerts[]` 与 `summary` 计数。绝不创建 profile 或写盘。 |
  | `POST /api/v1/companies/{company_id}/cost-analysis/v2/stock-invoicing/preview` | `{revision:int, source_revision:str, pricing_date?:str, estimates:{item_key:decimal_str}}`；校验修订号与品目存在性，零写计算 `before_estimates`/`after_estimates`、逐行变化 `changes[]`、保存后预计 `unacknowledged_alerts[]` 与绑定全量输入的 `preview_hash`；修订或来源过期返回 `409 COST_V2_CONFLICT`。 |
  | `PUT /api/v1/companies/{company_id}/cost-analysis/v2/stock-invoicing` | 原预览请求体 + `{preview_hash, confirm: true}`；在 `PRICING_LOCK` 内重算预览并复核 `preview_hash`、来源指纹与公司根目录实时 `(dev, ino)` 身份，自动清理已恢复正常或差异已变化的旧确认指纹，原子替换 `<company_root>/成本开票预估.json` 并读回核验；内容无变化返回 `changed: false` 不写盘。 |
  | `POST /api/v1/companies/{company_id}/cost-analysis/v2/stock-invoicing/acknowledge` | `{revision:int, source_revision:str, pricing_date?:str, fingerprints:{item_key:sha256}, confirm: true}`；核对每条指纹与当前活动异常一致后写入 `acknowledged_diffs`，同一未变化差异后续读取 `unacknowledged_alerts` 为空（前端不再重复弹窗，行继续保持红色警示）；差异数值变化或恢复一致时旧指纹自动失效。 |
- **成本分析「开票预估」→ 待开票任务包与官方模板填充路由（2026-12-09，`AUTO-05` / `COST-09`，`api/routes/costs.py` → `CostInvoicingBridgeService`，只读零落盘、强制同源）**：
  | 方法与路径 | 契约 |
  |---|---|
  | `POST /api/v1/companies/{company_id}/cost-analysis/v2/invoicing-package/preview` | 接收勾选品目 `lines[]`、票头信息、含税口径、可用额度及可选特定业务/附加要素；基于与 `stock-invoicing` 同一完整投影代际计算精确 `Decimal` 金额/税额与防卖超提示，执行 `INV-B01`–`B10` 与批量导入校验，返回带 `package_hash`、三层解释、推荐通道与 `skill_ref` 的 `invoicehub.invoicing_task_package/1` JSON（可直接交付 Agent）。 |
  | `POST /api/v1/companies/{company_id}/cost-analysis/v2/invoicing-package/export-template` | 接收同上载荷 + `template_base64`（上限 10 MiB `.xlsx`，整包上限 15 MiB JSON）+ `template_mode`（`auto`/`batch_issue`/`blue_detail`）；零阻断时按隐藏表 `excelVersion` 自动路由至 `pt:20260401` 四表或 `mx;20250501` 双表引擎就地全文本填充并读回核对，返回 `.xlsx` 附件与 `X-InvoiceHub-Template-{Version,Kind}`、`X-InvoiceHub-Output-Sha256` 响应头；任一规则阻断或模板异常返回 `422 INVOICING_TEMPLATE_REFUSED`。 |
- **单行合同价对照与偏差百分比（`COST-05`）**：
  - `POST .../quote`、`POST .../rules/preview`、`PUT .../rules` 及报价归档预览 `POST .../records/preview` 的 `lines[]` 新增可选 `contract_reference: {unit_price: decimal_str, price_basis: "net" | "gross"}`（正数单价，缺省省略，100% 兼容既有调用方）。
  - 报价结果行新增 `contract_reference: {unit_price, price_basis, compared_unit_price, difference_unit_price, deviation_percent}` 并在 `steps[]` 追加中文对照说明：严格按同口径（不含税对 `net_unit_price`，含税对 `gross_unit_price`）计算差额与偏差百分比（`HALF_UP` 至 `0.01%`），仅作偏离核对提示，绝不改动报价金额、税额或毛利率。

## 2026-11-26 工作区 Phase 2：跨公司全局检索（WS-11）与文件级增改移/通用浏览（WS-12）

- **WS-11 只读全局检索与项目索引**（`api/routes/workspace_search.py` → `CompanyViewService.search`）：
  | 方法与路径 | 契约 |
  |---|---|
  | `GET /api/v1/workspace/search` | 支持 `q`（或 `keyword`）、`search_scope`（`workspace`/`party`/`buyer`/`invoice`/`filename`/`all`）、`scope`（`all`/`company`）、`company_id`、`role`、`date_from`/`date_to`、`amount_min`/`amount_max`、`tax_rate`、`project`、`tag`、`sort_by`/`sort_dir`、`limit`（1..200）；严格只读已有投影与公司项目/标签元数据，绝不扫描磁盘、不建 `runtime/targets/<id>`、不切 `watch_dir`；返回 `items`（含 `company_id`/`dir_key`/`monitored`/`read_only`）、`directories`、`projects`、`stats`（含 `unbuilt_directories`）与 `truncated`。 |
  | `GET /api/v1/workspace/project-index` | 返回 `{revision, projects: {company_id: [project_names...]}}`，仅读已有 `项目归属.json` 与已建明细 CSV，供侧栏搜索折叠公司的项目。 |
- **首页日/周/月/年 Markdown 待办、日程时间与截止提醒接口（2026-12-29 / 2026-12-30）**（`api/routes/home_tasks.py` → `HomeTaskService`，独立 `runtime/local_state/home_tasks.sqlite3`，写路由统一同源校验、JSON 415/413/400 重复键校验与 `Cache-Control: private, no-store`，不改动 `API_CONTRACT_VERSION`）：
  | 方法与路径 | 契约 |
  |---|---|
  | `GET /api/v1/workspace/tasks` | 查询指定维度/周期任务（`scope`=`day`/`week`/`month`/`year`、`period_key`、`month=YYYY-MM`、`date=YYYY-MM-DD`、`include_completed`，以及可选 `deadline_limit=0..50`、`deadline_offset>=0`），一次返回 `tasks`（定时任务按日程时刻升序、无时间任务保持原序且勾选后原地划去）、`counts`、基于锚点日推算的四维度 `scope_counts`、按月日历标记 `calendar_days`（区分待办 `pending`、定时待办 `scheduled_pending`、个人截止 `deadline_pending` 与跨维度完成记录 `completed_on_day`，新增计数为 0 时省略）、单日联动 `date_activity`（含当日关联、当日完成及当日未完成截止项）以及 `deadline_limit>0` 时按本机时间聚合的全局跨周期 `deadline_reminders`（`as_of`、`overdue`、`upcoming` 独立计数与分页）。 |
  | `POST /api/v1/workspace/tasks` | 三模式复用：① 单条创建（`content_md` + 可选 `scheduled_time`、`deadline_date`、`deadline_time`，支持自动剥离 `- [ ]`/`- [x]` 前缀；`source_kind="tax_calendar"` 附带 `source_ref` 时同周期幂等去重返 `200`）；② 批量 Markdown 清单导入（`markdown`，单事务最多 50 条）；③ 原记录撤销恢复（仅传 `{"restore_token": "..."}`，单事务原样恢复原 `id`/`sort_order`/`completed_at`/日程与截止时间返 `200`，过期返 `410 HOME_TASK_UNDO_EXPIRED`，冲突返 `409 HOME_TASK_UNDO_CONFLICT`）。非法时间/缺日期/截止早于日程均返 `422`（`HOME_TASK_INVALID_TIME` / `HOME_TASK_TIME_REQUIRES_DATE` / `HOME_TASK_DEADLINE_BEFORE_SCHEDULE`）。 |
  | `PATCH /api/v1/workspace/tasks/{task_id}` | 合并后校验更新 `content_md`、`note_md`、`completed`、`completed_date`、`scope`、`period_key`、`linked_date`、`scheduled_time`、`deadline_date`、`deadline_time` 或 `sort_order`；显式清空日期联动清对应时刻，跨期移动关联日失效同步清 `scheduled_time`；勾选完成写入 `completed_date` 与服务端 UTC `completed_at`（严禁客户端直写），取消完成清零，不存在返 `404 HOME_TASK_NOT_FOUND`。 |
  | `DELETE /api/v1/workspace/tasks/{task_id}` | 删除单条待办并返回被删完整 `task`；带 `?with_undo=1` 时返回短期有界 `undo_token`（5 分钟 TTL）供前端 7 秒撤销条单事务原样恢复；不存在返 `404 HOME_TASK_NOT_FOUND`。 |
  | `POST /api/v1/workspace/tasks/clear-completed` | 清空指定 `(scope, period_key)` 下全部已完成待办并返回 `deleted_count` 与 `deleted_tasks`；带 `?with_undo=1` 且删除条数 > 0 时返回批量 `undo_token` 支持单事务原样撤销。 |
- **WS-12 工作区文件级增删改查与 6 字段手改**（`api/routes/workspace_files.py` → `CompanyViewService.files`，写路由统一同源校验 + 线程池执行）：
  | 方法与路径 | 契约 |
  |---|---|
  | `GET /api/v1/companies/{company_id}/directories/{key}/files` | 有界单层目录浏览（`subpath`、`q`、`ext`、`sort_by`、`sort_dir`，单层上限 2000 项），返回 `breadcrumbs`/`folders`/`files`/`can_mutate_existing`，标记并禁用符号链接。 |
  | `POST /api/v1/companies/{company_id}/directories/{key}/files/mkdir` | 经 `company_directory_guard.create_empty_subdir` 在 `subpath` 下创建空子文件夹，拒绝 `..`、Windows 保留名、冲突与链接。 |
  | `POST /api/v1/companies/{company_id}/directories/{key}/files/open` | 在系统打开文件或显示所在位置（`reveal: bool`）；拒绝链接，非监控发票目录返回 409 `COMPANY_DIRECTORY_READ_ONLY`。 |
  | `POST /api/v1/companies/{company_id}/directories/{key}/files/import-preview` | 零写冲突预览：返回每文件名在 `rename`/`skip` 策略下的 `action` 与目标文件名。 |
  | `POST /api/v1/companies/{company_id}/directories/{key}/files/upload` | 零额外依赖有界二进制流上传（`application/octet-stream`，单文件上限 50 MiB，复用 `request.stream()` 与 `O_EXCL` 绝不覆盖已有文件）。 |
  | `POST /api/v1/companies/{company_id}/directories/{key}/files/rename` | 单文件无覆盖安全重命名，同步迁移 `manual_overrides.json`；非监控发票目录返回 409。 |
  | `POST /api/v1/companies/{company_id}/directories/{key}/files/move/preview`、`POST /api/v1/companies/{company_id}/directories/{key}/files/move/{job_id}/confirm`、`GET /api/v1/companies/{company_id}/directories/{key}/files/move/{job_id}` | 跨公司/跨目录文件移动：先将源/目标目录路径哈希与 `(dev, ino)` 身份及源签名绑定进 `plan_hash` 并持久化计划（`runtime/local_state/workspace-moves/<job_id>.json`），显式确认在锁内复核目录身份后写 `running` 并按每文件追加 fsynced `.jsonl` 意图与观察日志再无覆盖移动、先持久化目标 `manual_overrides.json`（目标状态目录尚未初始化时为此显式写操作创建）再清理源条目；失联/中断只读 `GET` 回放 `.jsonl` 恢复逐文件结果，不自动重试。 |
  | `POST /api/v1/companies/{company_id}/directories/{key}/files/trash/preview`、`POST /api/v1/companies/{company_id}/directories/{key}/files/trash/{job_id}/confirm`、`GET /api/v1/companies/{company_id}/directories/{key}/files/trash/{job_id}` | 两步确认原生回收站删除：预览绑定源目录身份并生成持久化任务（`runtime/local_state/workspace-trash/<job_id>.json`）；确认时在锁内先复核目录身份与全部签名再写 `running` 与逐文件 fsynced 意图/观察日志（`.jsonl`）后调用 `move_to_trash`（失败即停止、严禁永久删除降级）；重复确认或失联中断绝不重做，提供只读 `GET` 回执查询；非监控发票目录返回 409。 |
  | `PATCH /api/v1/invoices/{invoice_key}/manual-fields` | 受保护手改字段（显式 API 编辑，WS-12 / WS-17）覆盖全部 10 项票头字段（`销售方`、`购买方`、`开票金额`、`发票号码`、`开票时间`、`税率`、`发票类型`、`特定业务类型`、`除税价`、`税金`），支持枚举与三项金额守恒校验（`|除税价 + 税金 − 开票金额| <= 0.01`，超差返回 `422`）、`original_fields` 快照与 `reset: true` 一键恢复原始识别、统一 `canonical_path()` 键与同锁内轻量同步成本校验表；同时提交 `source_path` 与 `target_id` 并在写锁内校验，行漂移或切换目录返回 409。Excel 自动同步（`sync_excel_manual_edits`）仍严格限定为 `MONITORING.md` 原 3 字段（`销售方/开票金额/发票号码`）。 |
  | `GET /api/v1/companies/{company_id}/directories/{key}/invoices/{invoice_key}`、`PATCH /api/v1/companies/{company_id}/directories/{key}/invoices/{invoice_key}/manual-fields` | 面向任意本地公司发票目录的单票详情（含 10 字段原始/手改值对照与 `review_reasons` / `ledger_warnings`）与 10 字段人工核对/恢复接口（同源校验）；非监控本地目录仅更新本机 `state_dir/manual_overrides.json` 与 `workspace` 完整代际（`export_to_source=False`，零写公司源目录），并同步轻量刷新本机成本工作簿；远程服务器来源拒绝写入。 |
  | `POST /api/v1/companies/{company_id}/directories/{key}/preview-jobs`、`POST /api/v1/companies/{company_id}/directories/{key}/preview-jobs/{job_id}/files/{file_number}/open-file`、`POST /api/v1/companies/{company_id}/directories/{key}/preview-jobs/{job_id}/files/{file_number}/open-location` | 面向任意本地公司目录的只读原票预览会话与受控系统打开接口（重验该目录投影与目录根边界，不切换 `watch_dir`、拒绝远程服务器来源；页图/文字层/原文/续租复用共享 `/api/v1/invoices/preview-jobs/{job_id}/...` 池）。 |
  | `GET /api/v1/companies/{company_id}/consistency` | 公司级一致性与待核对中心聚合接口（`only_issues` 可选）：只读汇集全公司发票目录的 `pending_invoices`、`format_groups`、`directory_health`、银行流水一致性 `bank_consistency`（余额链/连续性/页脚/重复/表外证据/未识别与断链文件/账户月度守恒）及 `period_checks`（银行/抵扣属期放错）。原 `/api/v1/consistency-report` 与 MCP `consistency_report` 保持兼容。 |

## 2026-11-26 工作区 Phase 1：公司级增删改查闭环与单目录深度查询增强

- **公司级 CRUD 与打开本地目录路由**（`api/routes/companies.py`、`api/routes/company_folders.py`，沿用同一 RLock、revision CAS 与同源校验）：
  | 方法与路径 | 契约 |
  |---|---|
  | `POST /api/v1/companies/{company_id}/trash-preview` | 带 `revision` 有界扫描公司根目录内容（文件/子目录数与字节数、`truncated`）并列出 `external_folders`（明确不受影响）；阻断缺失/链接目录、监控中目录、系统根/用户主目录/程序根或跨公司重叠，返回绑定根身份的 `plan_hash`。 |
  | `POST /api/v1/companies/{company_id}/trash` | 带 `revision`、`plan_hash`、`confirm: true`；复核根目录与全部外部目录实时身份、按 ID 序获取公司内已有状态子目录写锁，调用原生 `move_to_trash` 移入系统回收站/废纸篓并从 `companies.json` 移除公司登记（严禁永久删除降级，外部导入文件夹零改动）。 |
  | `POST /api/v1/companies/{company_id}/open-root` | 验证公司根目录为真实非链接目录后调用 `open_local_path` 在系统文件管理器中打开，并写 `companies.root_opened` 诊断日志。 |
  | `POST /api/v1/companies/{company_id}/folders/{key}/open` | 验证目标标准或自定义目录为真实非链接目录后调用 `open_local_path` 打开，写 `companies.folder_opened`。 |
  | `PATCH /api/v1/companies/{company_id}` | 原 `root_dir` 重定位补齐与本公司 `external` 自定义目录重叠检查；新增可选 `rename_root_on_disk: true` + `new_root_name`（与修改 `root_dir` 互斥，监控中或路径冲突拒绝，原子重命名公司根文件夹并同步迁移全部公司内子目录 `manual_overrides.json`，清单写失败自动回滚）。 |
  | `POST /api/v1/companies/setup-jobs` | 支持可选 `selected_standard_keys`（未选标准目录不建盘并记入 `hidden_subdirs`）与 `custom_folders`（`[{label, relative_path, role}]`，纳入同一 `plan_hash` 与无链接空目录创建）；缺省参数与旧版 100% 兼容。 |
  | `POST /api/v1/companies/detect` 与 `POST /api/v1/companies` | `detect` 新增扫描根内未被 6 类标准映射占用的真实一级子目录返回 `extra_folders`（跳过点目录、内部做账目录及链接，绑定 `extra_identities` 入 `plan_hash`）；登记时支持可选 `import_extra_folders` 以 `inside_root` 自定义目录一并纳入（零文件移动）。 |
- **单目录深度查询与排序增强**（`GET /api/v1/invoices` 与 `GET /api/v1/companies/{company_id}/directories/{key}/invoices`）：
  - 保留经典 `search_scope=invoice|filename|all` 单串子串兼容契约；新增 `search_scope=workspace|party|buyer`，支持空格分词多词 AND 匹配（`workspace` 覆盖销售方、购买方、票号、文件名、项目、金额、税率及标准百分数、大类、业务类型与开票日期；`party` 覆盖销售方与购买方；`buyer` 覆盖购买方）。
  - 修复 `date_from`/`date_to` 放行空日期行的缺陷（指定日期边界时严格排除空/非法日期）。
  - 新增 `amount_min` / `amount_max`（精确 `Decimal` 校验，非法或下限大于上限返回 HTTP 422）、`tax_rate`（支持标准百分数与 `__missing__`）、`project`（支持精确匹配与 `__unassigned__`）、`tag=__untagged__`、`sort_by`（`invoice_date`/`amount`/`seller`/`buyer`/`source_file`）与 `sort_dir`（`asc`/`desc`，兼容旧 `date_sort`，缺失值统一排尾）。
  - `directory_invoices` 在过滤前全量汇总目录级 `filter_options`（`invoice_types`、`business_types`、`tax_rates`、`projects`、`file_types`）返回给前端高级筛选栏；经典 `/api/v1/invoices` 保持原响应键集合不变。

## 2026-11-25 公司自定义与默认文件夹全生命周期管理及基准功能指向

公司清单路由新增 `api/routes/company_folders.py`（共享 `CompanyRegistryService` 的 RLock、revision CAS、同源校验与线程池执行），在保持单一活动 `watch_dir` 与公司主账簿/成本/凭证草稿口径隔离的前提下，开放自定义与默认文件夹的全生命周期管理及以默认 6 类目录为基准的功能指向（`cost_invoice_dir`、`issued_invoice_dir`、`expense_reimbursement_dir`、`bank_flow_dir`、`input_deduction_dir`、`payroll_social_dir`、`general`）：

| 方法与路径 | 契约 |
|---|---|
| `GET /api/v1/companies/{company_id}/folders/discover` | 只读扫描公司资料夹内直接子目录中尚未登记的文件夹候选（给出建议功能角色）、返回已隐藏默认目录列表与全部 `roles` 元数据；不建目录、不写清单。 |
| `POST /api/v1/companies/{company_id}/folders/create/preview` | 带 `revision`、`label`、`relative_path`、`role` 预览在公司资料夹内新建空文件夹的解析路径与 `plan_hash`；重名、嵌套、链接或系统保留名返回 `action: "blocked"`。 |
| `POST /api/v1/companies/{company_id}/folders/create` | 带 `revision`、`plan_hash`、`confirm: true` 与创建参数；在锁内重算计划并经 `company_directory_guard.create_empty_subdir` 只新建空文件夹并登记自定义条目，状态变化返回 409 `COMPANY_PLAN_STALE`。 |
| `POST /api/v1/companies/{company_id}/folders/import` | 导入公司内（`location: "inside_root"`）或公司外本机任意目录（`location: "external"`）；拒绝符号链接/junction、系统根/项目根/公司根以及公司内或跨公司重叠路径，按 `serialize_config_path` 记录路径并赋予基准功能指向，绝不移动或修改原文件。 |
| `POST /api/v1/companies/{company_id}/folders/{key}/update` | 带 `revision` 修改自定义或默认目录显示名、自定义目录功能指向（`role`），以及可选 `rename_disk: true` 同步原子重命名硬盘目录（当前监控中或存在写锁冲突时拒绝，清单写失败自动回滚硬盘名）。 |
| `POST /api/v1/companies/{company_id}/folders/{key}/remove` | 带 `revision` 非破坏性移除自定义条目或隐藏默认目录（`files_touched: 0`，硬盘文件零改动）。 |
| `POST /api/v1/companies/{company_id}/folders/{key}/restore` | 带 `revision` 恢复已隐藏的默认标准目录。 |
| `POST /api/v1/companies/{company_id}/folders/{key}/trash/preview` | 带 `revision` 对目录执行有界内容统计（文件数/子目录数/字节数、`truncated`、`is_external`）与可删除性检查（监控中、锁占用、链接或保护根阻断），返回绑定目录身份的 `plan_hash`。 |
| `POST /api/v1/companies/{company_id}/folders/{key}/trash` | 带 `revision`、`plan_hash`、`confirm: true` 与可选 `also_unregister` 调用原生 `move_to_trash`（macOS `NSFileManager` / Windows `IFileOperation`）移入系统回收站/废纸篓，严禁降级为永久删除；计划变化返回 409 `COMPANY_PLAN_STALE`。 |
| `POST /api/v1/companies/{company_id}/folders/{key}/promote` | 带 `revision` 与 `target_role` 将公司内（`inside_root`）自定义文件夹切换为该公司对应基准主标准槽位，默认把原主槽位目录保留为自定义文件夹，绝不移动或删除文件。 |

- **按功能指向分发**：`GET /api/v1/companies` 附带 `folder_roles` 并在每家公司 `subdirs[]` 中返回默认 6 类（含 `hidden` 标记）与全部自定义目录（`kind: "custom"`、`role`、`role_label`、`location`、`can_promote_to_role`）；`POST /api/v1/companies/{company_id}/refresh-data`、目录发票、同号检查（`same-number`）、属期核对（`period-folders*`）、`GET /api/v1/companies/{company_id}/bank-layouts?dir_key=...` 与 `GET /api/v1/companies/{company_id}/payroll?dir_key=...` 均按目标目录的基准 `role` 分发单目录能力，而公司级发票账簿、成本分析 V2 与凭证草稿仍严格只消费默认标准槽位。
- **跨路径导入选择器复用**：前端导入外部目录直接复用既有 `POST /api/v1/companies/pick-directory`（空对象 body），不新增桌面宿主 RPC 命令。

## 2026-11-23 解析器版本感知自动重算、成品油业务样式与工作区活动目录重算

- `storage/generations.py::publish` 在 `projection-manifest.json` 记录 `parser_versions`（`summary` / `cost`）；`MonitorSynchronizer._run_sync_locked` 在源文件未变化时额外检查 `parser_versions_stale`，缺失清单的旧工作区或识别规则升级后自动触发一次增量重建并回报 `parser_refreshed: true`（保留手改字段；重建后周期检查恢复零重解析）。
- `GET /api/v1/companies/{company_id}/directories` 的 `freshness` 在源文件未变化但 `parser_versions_stale` 为真时返回 `state: "stale"`、`parser_stale: true` 与“识别规则已更新”提示；`CompanyDataRefreshService` 非强制刷新亦会触发重建。
- Vue 工作区 `DirectoryPanel.vue` 与 `CompanyDirectories.vue` 为当前活动监控发票目录提供「重新汇总」按钮，调用现有 `POST /api/v1/bridge/rebuild`，完成后提示 toast、派发 `workspace:company-refreshed` 并刷新目录列表；切换目录或卸载时丢弃迟到响应。
- `extraction/classification.py` 登记 `BUSINESS_TYPE_REFINED_OIL = "成品油"`（PDF 左上角业务标签坐标、OFD 坐标/CustomTag 与 XML 显式业务字段触发；公司名/品名不触发），经典首页筛选新增「成品油」选项，单据索引 `CACHE_VERSION` 升至 3。

## 2026-11-23 草稿生成的品目与来源交接

外部 HTTP body 与 XLSX 列不变。工作区生成/改记入期通过 `_voucher_invoice_inputs` 成对捕获完整代际 `invoice_csv` 与其映射来源 `reference_status`，再经 `company_vouchers → CompanyPaths → prepare`；状态不从代际父目录、另一公司或活动 monitor 推断。无已建投影的旧根 CSV 公司继续读取根 CSV 旁的状态，CLI 也是同一入口；每次请求重新捕获来源，改记入期不能丢失状态路径。

`prepare` 在生成前严格读取品目表，生成后重读目录身份与原字节；损坏/未来版本拒绝生成，生成期间变化拒绝覆盖原审核表。服务等非货物先分离，只接受当前账套可用的已确认非库存科目；冲突或缺确认时保留金额及原票依据、空编码并列待补。现有 `jierui.validate` 同时阻止页面审核通过与 CLI/页面整月导出。人工表随后显式修正科目的既有流程保留，不触碰源票、投影或真实账套。该复核不承诺外部编辑器跨进程事务。

## 2026-11-22 首页局部刷新与合成浏览器门禁

经典首页继续经 `GET /api/v1/invoices` 按完整结果筛选/排序后分页，selection-summary 仍由后端按家族核对金额。读取成功后按 `target_id + invoice_key + source_path` 复用未变化行；全选/清空只同步当前页复选框，SSE 的相同内容不替换 DOM。临时→完整转换重新建立可操作行，位置键被其它源文件占用不得复用旧节点；失败保留上次列表，旧代次响应仍丢弃。失败后完整读取恢复时替换旧失败提示，并明确待保存目录尚未生效，不以保留草稿为由留下过期告警。翻页仅重置实际 `.table-shell` 内部滚动，普通后台刷新保留焦点/滚动/目录草稿。

开发入口 `browser_e2e.mjs` → 共享浏览器/夹具生命周期 → 真 FastAPI/Chrome 或配套 Chromium。三组各自新建临时资料，先关 context 释放 SSE，再有界停止夹具、清理父进程持有的根；失败保留合成诊断。首页故障控制与 JS 重绘注入只在开发 app 注册，不进入正常 API/OpenAPI，Linux CI 工作流不引入产品运行入口。执行与远端待验边界见[浏览器回归说明](../BROWSER_E2E.md)。

## 2026-11-21 成本 V2 服务与价格提示

公司成本 V2 新增下列接口，仍由成本路由在线程池执行；写入/预览沿用同源与 2 MiB JSON 限制：

| 方法与路径 | 契约 |
|---|---|
| GET `/api/v1/companies/{company_id}/cost-analysis/v2/item-types` | 返回来源 revision 与进销双方品名的标准名称、类型、来源侧；只读，不建 profile 或写文件。 |
| POST `/api/v1/companies/{company_id}/cost-analysis/v2/item-types/preview` | `{revision,types:{原品名:goods\|service\|expense\|fixed_asset}}`，未列名称保持，别名按最终标准名联动，同组矛盾类型拒绝；返回 changes/preview_hash。 |
| PUT `/api/v1/companies/{company_id}/cost-analysis/v2/item-types` | 原预览体加 `{confirm:true,preview_hash}`。成本锁→捕获 profile 的 monitor 同步锁→重新核对→既有品目表保存/兼容工作簿刷新→读回；无变化不写，来源/确认过期409、非法/坏文件422。明确归类会改品目表与兼容工作簿，普通 quote/analysis 不写。 |

GET `…/analysis` 增加 `service_margin={rows,unplaced,complete,basis_label}`；rows 为月份/项目、除税收入/人工成本/毛利/毛利率、state/reasons、收入 sources 与人工 cost_sources。只匹配明确 service 类型与同月非空项目，缺失不补零、未归属不猜配；保留单列 `service_costs` 和原货物 dimensions。`actual_sales` 提供价格监控使用的同源原月收入/成本/数量及来源。默认起月同时考虑购销和人工成本，纯服务公司不会漏掉更早期间。

GET `…/price-monitor` 增加 `uniform_markup`（state/sample_count/unknown_count/markup_percent/samples/依据）与 `alias_candidates={items,truncated}`。至少三个完整样本的实际加价率到 0.01 个百分点一致才增加 `uniform_actual_markup` 提示；候选同规格同单位、最多50组，来源可追溯，不自动合并或改价。原采购波动与最近票面税率仍取截至截止日的最近证据，不因起始月改变既有口径。Vue 查询失败清掉上一期间结果，公司映射变化与卸载丢弃迟到响应。

可重复浏览器入口：`PLAYWRIGHT_MODULE=<已安装模块> node scripts/dev/cost_v2_e2e.mjs`；可设 `COST_V2_E2E_CDP` 连接外部 Chrome、`COST_V2_E2E_OUTPUT` 指定截图/下载目录（默认 output/playwright/cost-v2，收尾清理）。临时独立配置与合成源、服务端单次已落盘响应503，核对原记录仅查询与 XLSX冻结金额；不替代正式入口、真实业务和平台验收。

## 2026-11-21 成本 V2 迁移对照与前端消费

| 方法与路径 | 契约 |
|---|---|
| GET `/api/v1/companies/{company_id}/cost-analysis/v2/migration` | 可选 `pricing_date`；只读返回 revision、rules_revision、legacy_migrated、complete、summary（same/different/needs_review/legacy_active/legacy_migrated/legacy_none）与 rows（v1 历史均价口径价、V2 无客户数量 1 的当前规则价、差额、旧加价率状态、“不沿用”时的 V2 价）。不写盘。 |
| POST `/api/v1/companies/{company_id}/cost-analysis/v2/migration/export` | 严格 `{revision,pricing_date}`；revision 与当前对照不符 409 `COST_V2_CONFLICT`，缺字段 422。返回内存 XLSX（V2开票参考/新旧对照/版本与口径，文本单元格、no-store），不改 v1 工作簿。 |

GET V2 增加 `legacy_migrated`、`customers` 与每品目 `legacy_state`、`v1_reference`。rules/preview 与 PUT rules 接受可选 `legacy_migrated`（品目 key 列表，完整替换）；省略时沿用已保存列表，非法 key 422；列表进入 preview_hash 与“无变化”判断。

前端：工作区“成本分析”模块选中公司默认显示 `CompanyCostsV2`，经典 `/costs` 独立访问且仍要求活动监控目录。页面 → `costV2.ts` → 上述接口；所有写入先 preview 再以 preview_hash+confirm 提交，409 重读不重放，网络/5xx 标未知并锁定直到成功读回。导出走 POST 附件 → blob 下载；Tauri 宿主的附件下载未验。

接手复核：归档未知时只查询原记录 ID，禁止生成新预览/ID，重新试算仍保留查询入口；查询失败保持锁定。规则/迁移的读回以父组件成功 GET 后替换的快照为准，相同 revision 也能解锁，缺失快照不放行；解锁只允许重新预览，不重发旧 PUT。快照刷新使规则/迁移旧预览失效，迟到预览/保存响应不得恢复旧确认；归档预览的两次读取之间亦核对当前公司和报价。

## 2026-11-21 成本核对、归档与分析接口

全部由 `api/routes/costs.py` 在线程池调用独立服务；JSON 写入/预览/导出沿用 2 MiB、重复键拒绝与同源保护。GET/报价/预览不写盘；只有明确确认保存的独立人工状态文件写盘，不触发 monitor/汇总或改旧工作簿。

| 方法与路径 | 契约 |
|---|---|
| GET `/api/v1/companies/{company_id}/cost-analysis/v2/inventory-setup` | revision 为来源指纹，返回 config_revision、ledger_hash、binding_state、setup、可用库存科目与 book_error；旧绑定变化仍可查看并重新确认。 |
| POST `/api/v1/companies/{company_id}/cost-analysis/v2/inventory-setup/preview` | `{revision,setup}`，规范化并展开品目别名，返回 before/after/preview_hash。 |
| PUT `/api/v1/companies/{company_id}/cost-analysis/v2/inventory-setup` | 原预览请求加 `{preview_hash,confirm:true}`；成本锁后取草稿锁、重核来源、原子替换与读回。旧确认/来源变化 409，非法科目等 422。 |
| GET `/api/v1/companies/{company_id}/cost-analysis/v2/records` | page≥1、page_size=1…100，返回记录库 revision、count 和元数据；历史读取不依赖发票目录仍在。 |
| POST `/api/v1/companies/{company_id}/cost-analysis/v2/records/preview` | `{kind:quote\|simulation,records_revision:int,request:{既有 quote 或 rules/preview 请求}}`；冻结输入、成本行、来源、规则版本和结果，返回 content/preview_hash，不归档。 |
| GET `/api/v1/companies/{company_id}/cost-analysis/v2/records/{record_id}` | 返回原归档内容/校验与记录库 revision；不存在 404，坏结构/校验或跨公司文件 422，保留原文件。 |
| PUT `/api/v1/companies/{company_id}/cost-analysis/v2/records/{record_id}` | 原预览体加 `{preview_hash,confirm:true}`；同 ID 同原请求返回原回执 changed=false，即使来源变化；同 ID 异内容、旧记录库版本或来源指纹变化 409，不覆盖记录。 |
| POST `/api/v1/companies/{company_id}/cost-analysis/v2/records/{record_id}/export` | 必须 `{confirm:true,content_hash}` 对应归档版本；返回内存 XLSX/no-store 附件，不写磁盘。未确认/版本不符 422；报价、成本规则、市场依据、版本与口径、试算前后对照。 |
| GET `/api/v1/companies/{company_id}/cost-analysis/v2/service-costs` | 返回 revision、source_revision、costs 与人工口径说明。 |
| POST `/api/v1/companies/{company_id}/cost-analysis/v2/service-costs/preview` | `{revision,source_revision,costs:{id:{month,project,amount,source}}}`；明确月份/非负金额/来源、项目可空，返回 before/after/preview_hash。 |
| PUT `/api/v1/companies/{company_id}/cost-analysis/v2/service-costs` | 原体加 `{preview_hash,confirm:true}`，重核修订/来源、原子替换并读回，无变化不写；旧确认 409。 |
| GET `/api/v1/companies/{company_id}/cost-analysis/v2/analysis` | 可选 start/end=YYYY-MM，缺 end 用本月，缺 start 用库存首月；拒未来月份/超过 100 年。返回 dimensions（month/item/customer/project）、收入/成本/毛利/来源、excluded、单列 service_costs、complete、as_of/period_state；当前月只到今天且 provisional，未知成本/毛利 null。item 是品类+单位，不是规格库存。 |
| GET `/api/v1/companies/{company_id}/cost-analysis/v2/price-monitor` | 同期间参数与非负十进制 price_change_percent（默认30）、minimum_margin_percent（默认0且<100）；返回成本异常、最近采购波动、实际低毛利、票面税率设置差异和 tax_suggestions，仅供核对。 |

原 GET V2 增加 `book_reconciliation`：state=matched/different/needs_review，差额=账面期末−发票滚动期末，未知保留 null；需明确期初、对照、逐月完整声明及实际读回，非月末/缺月/单位冲突/重叠分录不冒零。查询早于确认期初拒绝。公司进销存/草稿共用映射，比较遇坏/过期绑定返回 `COMPANY_STOCK_INVALID` 409；无配置保留原品类算法与提示。

来源/目录/账套/品目/人工成本与项目归属的变化使确认失效；归档文件独立修订，不改变报价成本版本。进程内锁不承诺外部编辑器/CLI 跨进程事务。旧 v1、已开快照及工作簿不切换；下方日期为当时状态，普通 quote 不自动归档。

## 2026-11-20 成本 V2 阶梯与市场参照

沿用下方四个 V2 接口；quote、rules/preview 与 PUT rules 的 `lines[]` 新增可选 `tier_amount` 和 `market_reference`。前者为用户明确输入的单行本次除税基准金额（不等于结果金额），后者为 `{unit_price,price_basis:net|gross,observed_on,valid_to,source}`；数值均须十进制字符串，缺省省略字段，显式 null/坏结构为 422。市场依据只用于当前请求，服务不会联网或持久化它。

规则新增 tiered/market，结构见[数据地图](DATA_AND_ALGORITHMS.md)。阶梯响应增加 `tier={basis,metric,from,to,kind,value,price_basis}`，to=null 表示末档；市场响应增加 `market_reference` 与已出价时的 `minimum_net_unit_price`。缺少金额档位依据、市场缺失/过期/尚未生效或依赖成本的规则遇到未知成本时保留 needs_review/null，不自动改用低优先级规则；固定价档位仍可给价但毛利未知。取整触及底线在 steps 中解释，最低毛利仍仅警告。

用户更改数量、tier_amount 或任一市场依据字段后必须重新试算；这些输入均已包含在 preview_hash，PUT 同内容核对失败 409、原文件不变。保存仅写规则；GET/quote/preview 不写投影、v1 状态或工作簿。现有前端尚未消费 V2，当前契约由纯引擎/公司 HTTP 回归锁定。

## 2026-11-19 公司成本 V2 首批后端

前缀 `/api/v1/companies/{company_id}/cost-analysis/v2`，由 `api/routes/costs.py → CompanyCostService` 在线程池执行；不新增 AppState 存储，不切活动目录或触发监控。旧成本四接口保留。

| 方法 / 后缀 | 请求与返回 |
|---|---|
| `GET /api/v1/companies/{company_id}/cost-analysis/v2` | 可选 `pricing_date=YYYY-MM-DD`，默认本机今天；返回 schema_version=2、company_id、pricing_date、revision、rules_revision、rules、items、inventory、sources、complete、warnings。数量/金额/价格为十进制字符串，未知为 null。items 保留 v1 SHA1 key，含品类结存成本、历史均价、最近价、税率与分开的 actual_issued/manual_issued_snapshot。 |
| POST `/api/v1/companies/{company_id}/cost-analysis/v2/quote` | `{revision, pricing_date?, customer?, lines:[{key,quantity,rule?,output_tax_rate_percent?}]}`；1—500 行不重复 key，数量须正数字符串。返回命中 rule、overridden_rules、解释 steps、价税金额、毛利/加价率与 warnings；特殊计税和未知成本返回 needs_review。 |
| POST `/api/v1/companies/{company_id}/cost-analysis/v2/rules/preview` | quote 公共字段 + `{rules_revision,rules}`，lines 可省略时默认全部品目数量 1；超过 500 个品目须显式选择。返回规范 rules、before/after 与 preview_hash；无品目时两组为空。 |
| PUT `/api/v1/companies/{company_id}/cost-analysis/v2/rules` | 同一 preview 请求 + `{preview_hash,confirm:true}`；重新试算和核对，保存后读回 rules_revision/rules。规范内容未变返回 changed=false，不写盘/增加版本。 |

示例流程：GET 获取 revision/rules_revision 与品目 key → quote 按客户/日期/数量查看当前规则 → preview 提交完整候选规则集 → 用户明确确认后 PUT 相同请求并附 preview_hash/confirm。`rules` 以规则 ID 为键；字段、算法与文件结构见[数据地图](DATA_AND_ALGORITHMS.md)。PUT 是完整替换规则集，不是局部 patch。

POST/PUT 同源、流式请求最多 2 MiB，顶层对象和字段严格校验、重复 JSON 键拒绝；不存在公司 404、非法日期/结构/规则/坏投影 422、内容超限 413、跨源 403。revision、试算内容、目录或来源冲突为 409 `COST_V2_CONFLICT`；文件 I/O 失败 409 `COST_V2_INVALID`，未知保存结果重新 GET，不自动重放。GET/quote/preview 不写成本文件或目标缓存；只读上次完整代际，不保证源票实时重新提取。

规则保存只改本公司成本目录中的独立规则文件；不修改旧状态/工作簿或执行真实记账。预览与保存由进程锁串行，前后校验公司/目录身份、完整代际、来源新鲜度、账套读回和规则指纹；无跨进程事务承诺。V2 前端/工作簿、后续规则与完整分析仍见 [COST-06](../PRODUCT_BACKLOG.md#cost-06)。

## 2026-11-19 应用内反馈（未部署）

`GET /api/v1/feedback` 只读本地配置、`issue_tracker_url`、环境白名单与未确认任务；`POST /api/v1/feedback` 接收 UUID、类型、标题、描述、环境选择与公开确认，同源与 32 KiB 限制后交独立 FeedbackService；`GET /api/v1/feedback/{request_id}` 只查询原中转回执，不重发。服务在 app 工厂独立接线，不新增 AppState 编排方法。GET About/打开表单不联网；未配置中转时由前端提供复制白名单脱敏信息并打开硬编码公开 GitHub Issue 页面的降级路径。

设置关于新增“建议与反馈” → 已校验 frame/token 的 navigate → App/WsModal，设置草稿保留；独立经典页进入 Vue 深链接，no_skin 保留。蓝框四项身份收进默认关闭的技术详情；平台架构不隐藏，更新流程/API 不变。

提交先写私有意图 → 单次 HTTPS 中转 → 中转先写回执 → 固定仓库 GitHub Issue；submitted 必须有 Issue 编号，未知只 GET 查询，网络/坏响应不冒充未发送。中转源码独立、不随产品启动，本轮无公网部署或真实 Issue。字段、secret、限流与恢复见[反馈设计](../FEEDBACK_DESIGN.md)。

## 2026-11-19 WS-02 候选目录与 WS-05 工资确认

- `POST /api/v1/companies/detect` 可带部分 `subdirs` 选择，返回各类 `candidates[] / selection_required`。同类多个非标准候选时必须明确选择，不能按首项猜；可显式选择标准名并另行勾选补建。仅接受本次候选/标准建议，plan_hash 同时绑定所选映射、选中目录及全部候选的身份。登记重检，未选 422，旧计划/同名替换 409；检测不写源目录。
- `GET /api/v1/companies/{company_id}/salary?reveal=true` 请求时读取登记工资目录内 `.xlsx/.xlsm`，返回 `files / candidates / confirmed / source_revision / tax_revision / current_month`。候选有不透明 `candidate_id`、明确月份、人员行、后端合计与费用科目分组；默认姓名/证件号脱敏，reveal 才返回原值。目录上限 100 文件/30 MiB、单文件 5 MiB，文件错误脱敏披露；同月多文件不合并择一。
- `PUT /api/v1/companies/{company_id}/salary` 同源写，携带 `{revision, month, source_revision, candidate_id, expense_path}`；服务端重新解析原表，忽略 UI rows。只补未指定行的明确费用科目路径；写入 `做账草稿/申报数据.json` 的工资明细，保留其他键。`{revision, month, remove:true}` 取消该月确认。无税文件/坏文件 409，来源或 revision 冲突 409 `SALARY_CONFLICT`，非法月份/金额/科目 422，未来月拒绝。未知写结果只重新 GET，不自动重发。
- 工资/社保与草稿生成共用 `DRAFT_WRITE_LOCK`；写前核对公司/映射、目录身份、文件 SHA 和税文件 revision。`prepare` 对未入账月份复核已确认原表；变更/缺失拒绝生成并保留旧审核表。页面与 CLI 共用应发工资计提：借明确费用/成本科目，贷应付职工工资；不生成发薪/扣税、不再次扣记社保个人部分。重生成沿用原有备份/审核保护。

## 2026-11-19 WS-06—09 接口与完整投影

公司目录列表的跨页勾选与批量标签允许非监控目录，标签仍携带标记文件 revision；预览、打印、改名和删除继续只接受活动监控目录。`GET /api/v1/companies/{id}/ledger` 增 `accounts`，只读显式期初与已提供序时账；往来核对消费同一份期初，未知与零分开，付款不得匹配未来开具的发票。

手动 `POST /api/v1/bridge/rebuild` 支持查询参数 `mode=incremental|full|verify`；daemon 与它共用候选生成及 manifest 发布。普通列表、成本、公司视图、单据与工作区草稿读取完整代际，固定 CSV/XLSX 仅作兼容导出。候选失败、来源/人工版本变化或迟到结果不推进 manifest；导出失败保留已发布结果，后续按导出回执恢复，不能覆盖未知手改。

`/api/v1/sources` 是独立只读来源域，不把服务器 URI 传入 watch_dir，不切换 TargetProfile 或 monitor。以下相对路由均以该前缀组合；写请求走现有同源门禁，picker 另走原生选择门禁。

| 方法与路由 | 请求 / 返回与边界 |
| --- | --- |
| `GET /api/v1/sources` | 收藏、连接/同步/快照状态、已汇总范围 `summarized_scopes`、分模块可用性与宿主凭据能力。标准 SMB/SFTP 的 `remote_write` 与 `change_cursor` 均为 false |
| `GET /api/v1/sources/mounted-shares` | 只读枚举系统当前已挂载网络共享卷（macOS `/sbin/mount`、Windows 远程映射盘、Linux `/proc/mounts`），不主动发起网络挂载 |
| `POST /api/v1/sources` | 名称、mounted 或 sftp 配置；只登记，不连接、不建立公司统计归属 |
| `POST /api/v1/sources/pick` | 原生选择已挂载共享目录，只返回路径草稿；不可用返回脱敏 503 |
| `GET /api/v1/sources/{sid}` | 查询状态、任务阶段/真实计数、代际、时效、覆盖能力与未接入模块 |
| `POST /api/v1/sources/{sid}/settings/preview` | 零写预演预算与 `binding: {company_id, role, scope_parent_id, binding_revision}`，返回确定性 `preview_hash`。空范围表示来源根目录，空绑定表示解除归属 |
| `PATCH /api/v1/sources/{sid}` | 同一设置提交 `revision`、`preview_hash` 与 `confirm: true`。来源、公司清单或范围版本变化返回 409，同公司同角色冲突返回 `binding_conflict` |
| `DELETE /api/v1/sources/{sid}` | 带 revision 忘记来源；运行中或活动预览租约阻断，仅清本机来源缓存 |
| `POST /api/v1/sources/{sid}/fingerprint` | 带 revision 显式确认已读取的主机指纹；候选变化拒绝 |
| `POST /api/v1/sources/{sid}/tasks` | probe/scan/download/summary；download 支持单 `entry_id` 或批量 `entry_ids`（上限 100）；summary 支持可选 `parent_id` 按子目录增量汇总，full/verify 控制解析/内容核验 |
| `POST /api/v1/sources/{sid}/cancel` | 请求取消独立 worker，保留完整快照和已完成副本 |
| `POST /api/v1/sources/{sid}/disconnect` | 取消并切离线，epoch 拒绝迟到提交，不删除完整结果 |
| `GET /api/v1/sources/{sid}/entries` | parent_id、keyword、page；200 项分页，返回面包屑、条目缓存态 `cached` 及当前目录含子目录的 `scope.files/bytes/readable_files`；可读数含受支持预览格式、与筛选和分页无关，不支持文件仍列元信息 |
| `GET /api/v1/sources/{sid}/summary` | 按 `parent_id` 匹配本目录或最近祖先完整汇总，支持服务端筛选排序与分页，返回 `invoice_stats`、账簿、`cost_error` 与 `stale`。此浏览范围独立于公司绑定范围 |
| `POST /api/v1/sources/{sid}/selection-summary` | 按勾选 `entry_ids`（上限 1000）与 `generation` 核对同票去重除税/税额/价税合计及 `selection_cost_breakdown` 成本拆组；代际不符返回 409 |
| `DELETE /api/v1/sources/{sid}/cache` | 显式清本机原始副本；任务和活动预览租约存在时拒绝，不改源文件或人工状态 |
| `POST /api/v1/sources/{sid}/previews` | 支持单 `entry_id` 或批量 `entry_ids`（上限 100）与 `allow_stale`；只接受完整校验副本，离线须明确同意，返回来源绑定租约、多文件清单与 `keep_alive_url` |
| `POST /api/v1/sources/{sid}/previews/{job_id}/keep-alive` | 复核来源租约/revision/条目版本后刷新闲置 TTL |
| `GET /api/v1/sources/{sid}/previews/{job_id}/text` | 单文件 XML 安全纯文本，拒绝来源/revision/条目版本失效及其它来源作业 |
| `GET /api/v1/sources/{sid}/previews/{job_id}/files/{file_number}/text` | 多文件预览指定序号 XML 安全纯文本（`text/plain`，`private, no-store`），校验来源租约与条目版本 |
| `GET /api/v1/sources/{sid}/previews/{job_id}/pages/{page}` | 单文件受限 PNG renderer，`private, no-store`，不开放本机路径 |
| `GET /api/v1/sources/{sid}/previews/{job_id}/pages/{page}/layer` | 单文件 PDF/OFD 预览文字坐标层，`private, no-store`，复用来源租约与条目版本校验 |
| `GET /api/v1/sources/{sid}/previews/{job_id}/files/{file_number}/pages/{page}` | 多文件预览指定序号受限 PNG renderer，`private, no-store`，校验来源租约与条目版本 |
| `GET /api/v1/sources/{sid}/previews/{job_id}/files/{file_number}/pages/{page}/layer` | 多文件预览指定序号 PDF/OFD 文字坐标层，`private, no-store`，校验来源租约与条目版本 |
| `DELETE /api/v1/sources/{sid}/previews/{job_id}` | 关闭/切换释放对应租约，不能释放本地或其它来源作业 |

每来源一个任务、全局最多两个，网络 I/O 在可终止 spawn worker。30 秒无进展超时，health/cancel 不等待网络。失败保留上次完整结果，发布先落盘再提升内存指针。重启中断显式未知。SFTP 验证固定主机密钥后才完成所选认证，标准 v3 提供弱版本。真实服务器、平台及成品另验。

BE-P3-02 由 `create_app` 将只读来源查询接到 `CompanyViewService`。一次公司请求固定两侧绑定，`directories`、`directories/{key}/invoices`、`ledger`、`projects`、`compare` 与 `cost-analysis/v2` 返回各自的来源元数据，包括 `source_kind`、`source_id`、`scope_parent_id`、`binding_revision`、`generation`、`last_complete_at`、`last_verified_at`、`snapshot_state` 与覆盖。公司清单的 `bound_source_roles` 供侧栏展示只读角色。在线待核验和离线均可显示上次完整代际。源身份冲突、缓存损坏及未汇总显式诊断。不适用的文件夹操作、源文件写入、刷新、凭证和导出能力返回 409 `read_only_remote_unsupported`。定价规则与手填预估的预览绑定来源修订，未知保存先 GET。

BE-P3-03 为既有 `scan`/`summary` 增加仅由后端适配器启用的[变更游标分支](../SERVER_CONNECTION_AND_CACHE_DESIGN.md#source-change-cursor)。不新增路由/客户端参数。worker 在锁外固定基线或续接并校验日志，构建目录、缓存及已发布范围的汇总候选；服务在来源登记锁内校验 epoch、revision 与旧清单，再一次替换本机来源 `snapshot.json`。目录浏览、汇总与绑定公司都读该清单的指针；迟到结果或写入失败不推进游标。回退使用既有 `scanning` 阶段，已知授权变化且未闭合时旧预览/公司消费暂停；持久诊断计数留在本机。标准挂载/SFTP 仍显示 `change_cursor=false`，`SourceBindingStatus.vue` 与 `ServerDirectoryPanel.vue` 仅基于 `capabilities.change_cursor` 区分「可靠变更游标」与「目录轻量核对」，不暴露或发送原始游标与远端 ID。

BE-P3-01 新增 `PUT /api/v1/sources/{sid}/credential`，接受 `revision`、`auth_mode`（`ssh_agent`、`credential_password`、`credential_key`）以及仅凭据模式使用的 `secret`。`DELETE /api/v1/sources/{sid}/credential?revision=…` 撤销保存的凭据。切回 SSH Agent 时显式 PUT `ssh_agent`。来源资料返回 `auth_mode` 和已登记引用的 `has_credential`，系统条目已缺失时在连接任务返回 `auth_required`。无宿主返回 503 `credential_store_unavailable`，版本变化或运行中的任务拒绝写入。响应未知时先 GET 来源核对当前版本。前端 `SettingsSourcesPanel.vue` 与 `ServerSourcesPanel.vue` 通过共享 `SourceCredentialEditor.vue` 接入该契约（`SettingsSourcesPanel.vue` 保存设置亦已对齐 `POST /settings/preview` + `confirm: true` 两步预演确认），`ServerConnectModal.vue` 继续保持无密码输入，凭据表单只发送当次输入并于提交/切换/卸载时立即清空。

凭据只在固定本机来源写 API 和私有 Host RPC 间传递。只有 owned backend 可调用 `credential_put/get/has/delete`，再经一对一进程管道把任务所需的秘密交给 worker。来源任务通过 OpenSSH 复核已确认的主机密钥。密码由 askpass 单次交付，私钥仅在握手过程中以受限临时文件提供。移除来源或确认变化后的指纹先撤销旧引用，系统库完成清理后返回成功。

## 2026-11-19 WS 既有后端保护

- `PUT /api/v1/companies/{id}/payroll` 仍为显式确认接口。社保保存与草稿生成 / 编辑 / 导出共用进程内写锁；在锁内核对 SHA，并在原子替换前重读 SHA 与目录身份。非法数值、人数、费率、月份或整批任一行格式不合法返回 422 `PAYROLL_INVALID`，不写任何月份；至少一方应缴金额须已知，显式零有效，另一方不适用可空。
- GET / PUT payroll 的申报文件读取上限 2 MiB，拒绝根 / 草稿目录 / 文件链接；`社保明细` 或其中月份 / 金额 / 险种结构损坏返回 409 `PAYROLL_TAX_UNREADABLE` 并保留原文件。目录替换、revision 变化或保存失败返回 409 `PAYROLL_CONFLICT`，仅重新查询，不自动重放；未承诺外部 CLI / 编辑器的跨进程事务。
- `GET .../vat-filing` 的连续前期若有未通过的手工测算，后续月份的 estimate 保持 `needs_review / null`，blocker 为 `TAX_CARRY_UNRESOLVED`；起始异常仍返回原 `TAX_CARRY_MISMATCH` / `TAX_EVIDENCE_MISSING` 等原因。只查询后续月也不能跳过前期。无连续手工假设的断档不推断留抵，下一段仍需用户显式确认 opening_credit。

## 2026-11-17 P3 接口与流程

- `GET /api/v1/companies/{id}/bank-layouts?files=1` 每文件增 `recognition:{kind,rows,chain_ok,breaks,footer:{ok,message},message}`，kind 为 builtin/confirmed/unrecognized/receipt/unavailable；返回 `recognition_complete`。32 个冷文件/5 秒后返回待核对，刷新继续；目录列不全整体拒绝。识别后复核公司根、目录、文件签名和档案哈希，变化 409。只有未识别文件有映射按钮。
- preview/save 增 `account_fixed`，与源字节、映射和 revision 一同绑定；保留前导零，有账号列时必须完整唯一且相符，未映射的已识别账号列也不能隐藏冲突。档案含业务账号，只能私有保存；不改源文件。
- CLI `python -m invoice_hub.bank <PDF/CSV/XLSX或目录> --company <显式公司根>` 读取同一档案；不猜父目录，全部输入须在该公司内。凭证 `prepare` 及页面生成同入口，页面使用公司映射的银行目录；原 BOC 优先且先对账单后回单。
- `PUT .../voucher-drafts/{name}` 每凭证增 `delete_rows:[已有行号]`、`add_lines:[{row:唯一负整数,summary,code,debit,credit,supplier}]`；最多新增 100 行，最终 1—500 行，不新建/删除整张凭证。响应增 added_rows/deleted_rows。结构编辑与导出共锁、带 SHA revision，审核通过仍走同一 validate，失败整批不写；来源迁到首行，公式/合并审核表拒绝。保存未知只查询审核表，读失败保持写锁定。
- `GET .../vat-filing` 行增 `tax_basis:{amount,label,source_kind}`、`tax_rate:{value,label}`、`rule_candidate`；增 `tax_total:{amount,status,excludes,start,end,snapshot_id,missing}`，排除 income，与本次快照/期间绑定。候选未签署，自动税种和完整合计保持 null/needs_review，不能将 VAT 小计冒充全部税费。
- 做账的公司凭证/税费页不预加载经典 active-target frame；首次访问经典标签后 v-show 常驻。合成浏览器不拦截 HTTP，使用真实源读取、CAS 与保存。

## 2026-11-17 P2 接口与恢复

- `GET /api/v1/invoice-tags?include_usage=1`：usage 按全部登记公司的可见标记、票号全局去重；usage_unavailable 列不可读公司，usage_complete=false 时显示“已知 N 张”。普通查询保持轻量。删除定义后无该标签计数。
- 往来比较 `records.a` 增 `flow_match:matched|unmatched|null`、`project` 与 `project_source:remark|manual|null`；项目沿用人工优先规则。只有真实匹配家族可为 matched；红冲/源过期/银行错误为 null。unmatched 还要求发票月有完整对账单期间，局部交易表不能证明未匹配。凭证墙不在前端推断。
- `GET /api/v1/companies/{company_id}/bank-layouts?files=1` 返回 revision、layouts、files[{file_ref,name}]。file_ref 绑定公司/根/目录/相对文件/签名，10 分钟有效；不接受任意路径。`POST /api/v1/companies/{company_id}/bank-layouts/preview` 带 file_ref 和可选 mapping，返回 columns、guessed_mapping、至多五行 sample_rows、balance_chain{ok,breaks,direction}、save_blockers[]、layout_hash、revision。save_blockers 是保存时同一 `statement()` 检查（例如缺唯一本方账号列）的预判，非空时页面禁存。预览只读，计划绑定文件 SHA、映射、当前 revision，5 分钟有效。
- `POST /api/v1/companies/{company_id}/bank-layouts` 带 mapping/layout_hash/revision，重读源、验证唯一方向/完整余额链/账号后原子保存。409 刷新不重放；网络/5xx 结果未知只能 GET 档案查询 layout_hash。公司 bank reader 对新文件重新校验方向与余额，profile 哈希变化清缓存；原 BOC 优先。CLI 和生成凭证未接此档案。
- `GET /api/v1/companies/{company_id}/vat-filing?start&end` 返回 revision、snapshot_id、分月六税种 rows 和增值税 totals；空范围仅已保存记录的首末月（无记录为当月），页面明确展示覆盖期间，最多 120 月。未知值 null 不作零，不完整期间无合计。
- `PUT /api/v1/companies/{company_id}/vat-filing` 带 revision 与 months{YYYY-MM:{tax_type:{declared,paid,source,assessment}}}；单税种 null 可移除记录，金额只接受到分十进制字符串，确认的零也需来源。一般纳税人普通一般计税的 assessment 仅手工明确输入四项值与 user_assumption/ordinary_only；保存不执行报税/付款/草稿更新。GET 的结果与解释同源且绑定身份/记录快照；未知写响应只查询，比较完整记录和手工输入，409 不自动重放。
- 所有上述写操作经同源校验和线程池，跨进程锁位于 runtime/company-p2-locks，不写真实账套凭证目录。状态损坏、链接或目录替换拒绝写入，保留原文件；错误不暴露内部 OSError 路径。

## 2026-11-17 工作区 P1 接口补齐

- B1：`GET /api/v1/invoices` 与公司目录列表的 `stats.all/filtered.total_amount` 改为两位十进制字符串；后者先应用标签与其它筛选、后统计、最后分页。同票家族只计一次，新增 `total_amount_valid_count/missing_count/conflict_count`（完整字段名均以 `total_amount_` 开头）；Vue 兼容旧数字类型一个版本。
- B2：`POST /api/v1/companies/detect` 只读返回根状态、六类子目录、文件数（受限或不可读为 null）与绑定目录身份的 `plan_hash`；不登记、补目录或切换 monitor。`POST /api/v1/companies` 带 `revision/plan_hash/create_missing`，重检后仅补选中的缺失空目录。执行意图、每个目录和登记结果保存在 runtime；`GET /api/v1/companies/registration-jobs/{plan_hash}` 查询。迟到检测被丢弃，未知写响应锁定查询，同一计划不执行两次，目录替换为 409。`failed` 只在写公司清单之前记录：同一计划再次提交时旧记录改名保留（`<plan_hash>.failed-<ns>.json`）并重新执行；Vue 读到 `failed` 自动重新检测，冲突/计划过期后提供“重新检测”按钮。
- B4：`GET /api/v1/companies/{company_id}/voucher-drafts` 返回逐审核表及顶层 `months:[{month,vouchers,approved,blocked,exported}]` 和 `index_errors`；读取不改工作簿或导出历史。`POST /api/v1/companies/{company_id}/voucher-drafts/{name}/export` 支持 `dry_run:true`，仍校验 revision 和制单人，返回 format、columns、unmatched、至多五行 sample_rows、months 的整月阻断原因。可选 `month` 同时限制预览与正式导出；空值为当前审核表全部月份。页头月份来自索引，导出数量为当前审核表对应月份的后端值。
- 正式导出仍须 `confirm:true`；Vue 生成 `request_id`，执行前落盘意图，完成后落盘结果，`GET /api/v1/companies/{company_id}/voucher-drafts/{name}/export-jobs/{token}` 读取。中断、未找到或损坏记录均不能视为未执行；未知响应只读结果，服务端同 token 不重放。`export()` 运行前的确定拒绝（`VOUCHER_DRAFT_INVALID/BOOKS_UNAVAILABLE/CONFLICT`）照常返回错误，回执记为 `state:rejected`（带 `code/message`）；Vue 报错后只 GET 一次回执，`rejected` 才放开导出按钮，`unknown`/读不到保持只读查询。`VOUCHER_DRAFT_UNREADABLE` 可能发生在写出中途，仍记 `unknown`。页头“导出凭证（N）”为已审核未导出张数。旧无 token API/CLI 调用保持兼容。
- B6：`GET /api/v1/companies/{company_id}/cost-tax-profile?month=YYYY-MM` 只读公司生效身份与该公司的已保存销项率，返回 `source:company|fallback` 与 month。嵌入成本页按 2026-11-10 用户决定只锁纳税人身份（隐藏身份选择器，显示公司身份胶囊或“未设置，按…计算（回退口径）”），销项税率选择器与保存按钮保留可改，后端 `save_reference_status` 继续拒绝与公司清单不一致的身份；保留品目表。该只读接口当前没有页面消费方。实际 v1 成本投影仍按当前月身份计价，不将历史查询当作历史工作簿重算。
- 已登记公司的手动汇总只读同公司映射的开具目录，缺失/链接不能回退到全局；未登记来源保留旧配置。API、daemon、后台子进程、手动汇总共同传递开具来源；缓存来源不匹配时页面、工作簿均排除旧销项并提示重新汇总。开具目录仍不被 monitor 自动扫描。


## 2026-11-16 工作区对话框遮罩桥

经典页面 → 外壳新增展示消息 `{channel:"invoicehub.workspace.v1", token, type:"modal", open:boolean}`：`workspace-embed.js` 观察 `.modal-backdrop` 可见性，变化时（rAF 合并）发送，`DOMContentLoaded` / `pageshow` 报告当前态，`pagehide` 补发关闭。`ClassicModuleView` 沿用同源 + 当前 frame window + 当前 view token 校验，写入 `modules.modals[module]`（仅活动模块为真）；`App.vue` 据此显示 `.ws-module-scrim`，当前 iframe 提升到遮罩之上。重载、`load`、隐藏与卸载都清除状态。消息只影响外观，不触发任何对话框动作或 API。适配器资源版本 `20261116-prototype-2`。

## 2026-11-16 项目列与比较凭证（WS-03 / WS-04）

`GET /api/v1/invoices` 及活动公司目录列表分页后附加 `project`、`project_source=manual/remark/conflict/none/unavailable`；项目读取失败保留发票列表并返回 `projects_error`。不写投影、不改变行身份与金额。人工归属来自当前公司根，备注来自当前成本明细。

比较结果增加 `summary_details[{label,value,steps,record_ids}]`、每条 `records.a/b[].detail`。往来结果增加 `receipts[]`（日期、收付双方、金额、用途、来源页、匹配明细与可选 preview）；回单 → 对账单流水 → 发票的 ID 来自后端既有算法。跨期间匹配说明隐藏记录，不生成不可见行的预览。

| 方法与路径 | 输入 / 输出与边界 |
|---|---|
| `POST /api/v1/companies/{company_id}/receipt-preview-jobs` | 严格接受后端 `preview={kind:receipt,company_id,receipt_id,token,page}`，无路径字段；复核公司 / 目录 / 源文件与 SHA，返回 `initial_page`、受限 PNG 页模板、续租 URL |
| `GET /api/v1/companies/{company_id}/receipt-preview-jobs/{job_id}/pages/{page_number}` | 返回 PNG，渲染前后复核来源；不能跨公司访问 |
| `GET /api/v1/companies/{company_id}/receipt-preview-jobs/{job_id}/pages/{page_number}/layer` | 返回 PDF/OFD 预览文字坐标层（`private, no-store`），读取前后复核公司/目录/SHA；不能跨公司访问 |
| `POST /api/v1/companies/{company_id}/receipt-preview-jobs/{job_id}/keep-alive` | 同源续租，复核目录和源文件版本；闲置过期 / 未知 job 为 410，来源变化为 409 |

回单响应 no-store；不返回源绝对路径，作业仅内存。Vue `CompareGallery` 每组最多六项，只有后端 preview 才请求，回单打开对应页；隐藏标签卸载缩略图并关闭大图，停止续租；恢复重新核对，迟到结果丢弃。非监控发票仍不能预览，回单是独立只读能力。

## 2026-11-14 WS-02 后端与 WS-01 皮肤隔离

- 原有补建 API 不变：`plan_hash` 新增根与每级目录身份绑定；同名替换返回 `COMPANY_PLAN_STALE`，执行中变化列入 `failed` 并保留已创建目录；逐层 mkdir 拒绝链接、junction 与文件父路径。公司 `root_status` 可返回 `outside_root/unreadable`，子目录均为 `root_unavailable`。登记前复核新建目录；清单 / 任务嵌套损坏分别以既有 409 `COMPANY_REGISTRY_CORRUPT/COMPANY_SETUP_STATE_INVALID` 拒绝。
- 工作区与显式 `workspace_embed=1` 页在首屏注入同一隔离名单；Ink Pulse / Animal Island 不注入活动 CSS，Vue 与经典公共皮肤消费者后续读回也不应用。只影响展示，不写偏好、不删资产；独立经典页面沿原设置，浅色 / website-dark / no_skin 保留。皮肤页展示暂停范围，公共脚本版本为 `20261114-workspace-skin-isolation-1`。

## 2026-11-14 工作区缓存与临时识别（WS-01 第五阶段）

`/workspace/` 外壳常驻首页 / 临时识别 Vue 视图，以及首次访问后各自常驻的六个经典 iframe。`GET /costs|documents|bookkeeping|ocr|consistency|settings` 仅在 `workspace_embed=1` 时注入固定嵌入资源；`/skins` 与 `/invoices/{key}` 保持模块内详情导航，普通经典入口保持原控制器。页面桥携带每个浏览上下文的 view token，只接受同源、当前 source window 和 token；隐藏模块不能发起外壳导航。当前刷新替换该模块上下文，旧 window / token 不再消费。

外壳单一 SSE 消费监控 / 目录 / 汇总变化及重连，刷新 health/settings/companies 并通知目录列表。当前 iframe 继续用原 SSE 控制器；隐藏时只关闭 transport，事件监听保留，恢复后 onopen 按原规则重新核对。普通模块切换不重载页面，首页标签只在首页显示；批量入库沿用 sessionStorage 的 target / key / path 草稿，经 `workspace:navigate` 进入单据模块并显式接收新批次。“更新”进入设置的 `#about`，恢复参数和皮肤同步各缓存页面，迟到皮肤读取不得覆盖更新的恢复状态。

Vue `/workspace/temporary` 共用下方临时 API 与独立 worker，队列排序按 ids 提交，不扫描父目录；隐藏停止轮询并丢弃未复核的结果 / 预览，返回复核。另有 worker 运行且查看旧历史时同时检查两份来源；复制之前再 GET 当前 session，TSV 只含业务列。创建响应未知只提示查历史，不自动再次 POST。桌面拖入允许固定 origin 的经典首页和该临时页面（含尾斜线），其它工作区路径仍拒绝，不改变 OpenAPI 操作集合。

## 2026-10-09 桌面交接完善

两平台Tauri启动在原有严格build/ownership/静态页验证后，要求OpenAPI存在临时识别pick/drop/sessions、`GET /api/v1/cost-analysis/view`、删除计划POST、状态GET和确认POST；缺方法或路径拒绝接入。原生拖入仅送至固定http://127.0.0.1:8766的首页路径，允许selection_return/no_skin等页面状态查询，不对详情/其它来源开放。Windows删除结果同时要求成功HRESULT、未aborted及回收站目标；结果不明保持停止和核对提示。

## 2026-10-09 勾选操作、来源追溯与按需预览

| 路由 | 契约 |
|---|---|
| `POST /api/v1/invoices/trash-jobs` | 同源；必须 `target_id + items[{invoice_key,source_path}]`，最多10000条；核对当前记录、目录、非链接原文件，生成5分钟确认计划，返回不透明 job_id、相对文件名清单，不移动文件 |
| `GET /api/v1/invoices/trash-jobs/{job_id}` | 只读执行日志，返回 state/trashed_count/files；404表示计划不存在，不能当作删除未执行而重发 |
| `POST /api/v1/invoices/trash-jobs/{job_id}/confirm` | 同源，必须 `confirmed:true`；活动目录锁与非阻塞同步写锁内复核全部源签名，再逐项复核并调用原生废纸篓；409表示校验或同步占用失败，prepared仍未执行；非prepared只返回旧结果、不重复移动 |

删除计划状态为 prepared/running/completed/partial，逐文件为 pending/moving/trashed/failed/unknown。原生操作前记录 moving、完成后记录 trashed；系统不确认或进程中断时不得自动重试，页面“读取执行结果”只发 GET。没有永久删除回退。成功或部分执行后清理预览缓存，发送 `invoices.trashed` 诊断事件并沿既有后台同步重建投影，`monitor.sync_completed` 刷新消费者；不启动 monitor，不删除手改覆盖。上述API均 private/no-store。

勾选合计每个 project 新增 `source_invoices`，带已校验的 invoice_key/source_path/file_name/invoice_number/target_id；搜索与税率过滤仅作用明细，顶部金额口径不变。来源链接在同标签 sessionStorage 保存30分钟的勾选、首页筛选、分页、汇总搜索/税率，URL只带返回 token；`GET /api/v1/invoices/{invoice_key}` 可携带 target_id/source_path 并在读取前验证，过期位置返回409。详情左上角返回后重读汇总，目录切换或临时投影禁止恢复勾选。

首页预览保留完整选择作为导航队列，创建 `/api/v1/invoices/preview-jobs` 时仅发送当前1条和捕获的 target_id；后端原有100条上限继续约束直接批量API，不再成为全选预览的门槛。前后翻阅及序号跳转按需创建当前文件作业；文件名下拉每窗最多100项，PNG/XML、缓存、页数、保活和恢复保护不放宽。删除确认清单也按100项分组。首页与详情脚本、独立 selection-workflow.css 使用 `20261009-selection-6`。


## 2026-10-09 临时识别接口与流程

预览新增 `GET /api/v1/temporary-recognition/files/{file_id}/preview`（name/type/pages/reason/size）、同路径 `/text`（JSON 纯文本）和 `/pages/{page_number}`（PNG）。草稿凭不透明选择 id，历史额外传 `session_id` 并校验归属和整个线程的源有效性；未知/过期选择404，源失效409，渲染错误按现有预览服务返回。各次读取前后复核来源，页面每3秒复核，失败清空内容并提供重新读取。缓存回收后自动按原身份重建并保留页码。队列和历史结果各有预览按钮，返回保留队列顺序，操作列不进入 TSV。

`/api/v1/temporary-recognition` 独立于活动 TargetProfile；所有响应 `private, no-store`。写入保持同源检查，原生选择/拖入在 Tauri 中要求固定 origin。

| 路由 | 契约 |
|---|---|
| `GET/PUT /api/v1/temporary-recognition/settings` | batch_limit（1–50，默认20）、auto_open（默认true） |
| `POST /api/v1/temporary-recognition/pick` | 原生多选返回不透明 id、name、size；取消返回空 files |
| `POST /api/v1/temporary-recognition/drop` | Tauri 同源页面登记原生拖入 paths；非宿主返回409，改用选择器 |
| `GET/POST /api/v1/temporary-recognition/sessions` | 历史列表 / 按 ids 顺序创建一批识别，已有运行任务时409 |
| `GET/PATCH/DELETE /api/v1/temporary-recognition/sessions/{session_id}` | 校验源文件并读取 / 改 title / 仅删除缓存记录；运行中禁止改名、删除 |

页面 → picker 或桌面原生 drop → 短期选择 id → 独立 Python worker → 每文件原子发布进度 → 弹窗识别列表。普通浏览器 File 不含可信本机路径，拖入后须在原生多选框确认位置；不把上传副本冒充原文件。Tauri `pick_temporary_files` 是新增固定私有 RPC 枚举，不携带页面提供的任意命令；桌面仅向固定 localhost 首页发送拖入路径事件，不提供 IPC 或 Host RPC token。

原文件缺失、移动、替换或内容变化时返回 unavailable 文件名且省略整个线程 items；查看、自动刷新和复制均重新校验。关闭弹窗保留草稿，识别继续；关闭 backend 收束 worker。关闭自动打开时通过“查看本次识别结果”或历史进入。图片/纯扫描件需 OCR，当前临时功能不启用 OCR。


## 开发工具交接流程

本仓库有改动的任务在标记完成前按[收尾清单](AGENT_TASK_MAP.md#task-closeout)更新文档。`python -B -m scripts.dev.check_doc_sync` 接收明确的 `--project`、`--task` 和可选的 `--state-root`。退出码 0 表示未发现必改文件漏改，1 表示缺更新，2 表示无法核对。检查不改工作树或任务状态。跨线程先按[开工步骤](AGENT_TASK_MAP.md#task-start)核对中断前的差异。

[交接工具](../AGENT_HANDOFF.md) CLI：init/bind 登记线程别名 → ticket/resolve 定位 → resume 一次读摘要 → claim 内置一次现场校验 → release --input 一次保存并交出。resume 默认不哈希目录，--verify/check 才显式核对；show --section/--full 按需展开。引用歧义不猜最新，无轮询、无网络读取聊天。增量事件 fsync 后仅更新本任务 CURRENT 与变化的 INDEX，revision 过期拒绝写入。

功能约束按需读取：[页面/单据/预览/皮肤](rules/WEB_UI.md)、[监控与关闭](rules/MONITORING.md)、[做账](rules/BOOKKEEPING.md)、[Tauri 宿主](rules/TAURI_HOST.md)、[构建与发行](rules/RELEASE.md)。先按 [任务快速索引](AGENT_TASK_MAP.md#quick-lookup) 定位全部命中项，再读取规则全文及对应实现章节；AGENTS.md 保留全局必读规则。

## 税务工作台接口草案（2026-09-11，未注册）

拟议的单税/多税计算、nullable 公司绑定、角色检测、异步归集、取消、快照读取、归档、申报期限与申报表映射见[设计第 6—7 节](../TAX_WORKBENCH_DESIGN.md)。当前 main 未接入这些路由；设计不改变本文件下方已有 API 契约。

后续链路为 `独立 tax router → 规范化输入/TaxWorkspaceService → 来源快照 → Decimal 引擎 → 同源结果与解释`。归集不得改变 `watch_dir`、成本投影或 W8/W9 状态；缺资料逐项阻断，旧绑定/任务/规则的完成结果不能覆盖新场景。实施时同时更新 API、SSE 重连消费、前端文本、缓存版本与契约。

补充原生目录选择草案：`POST /api/v1/tax/workspace/pick-directory → platform.pick_directory → owned Host RPC pick_tax_company_dir → 系统单目录选择窗口 → 待保存草稿 → detect → PUT workspace`。这是尚未实现的独立税务 picker 草案；WS-02 已另增公司资料夹选择用途，不能把税务草案当作已实现产品能力；空请求、固定枚举、同源与 ownership 校验，选择成功仅返回 `selected_path/requires_save`，取消保留旧草稿，失败脱敏 503。草稿改变或页面关闭后丢弃旧请求返回，不因选择动作切换 `watch_dir` 或自动保存。

申报衔接草案：`GET /api/v1/tax/filing-calendar` 只读返回申报期限与顺延，必须带来源与核对日期，未核验期间标注而不是给出推算日期；`GET /api/v1/tax/runs/{run_id}/form-mapping` 把一次运行映射到适用表式与行次，绑定表式版本，表式变更后返回 `stale` 而不是旧行次。期限信息只作提醒，不构成已申报证据；缺表式样例时不输出行次。来源分级与签署要求见[政策来源与核验](../TAX_POLICY_SOURCES_AND_REVIEW.md)。

入口偏好草案：在现有 `GET/PUT /api/v1/preferences` 扩展 `tax_calculator_placement=floating|header` 与可选归一化 `tax_calculator_anchor`。20px 图标在界面内悬浮，或固定在置顶栏“首页”按钮左侧并纵向居中；置顶入口使用模块导航之前的独立工具槽，不插在各模块之间，同一页面只显示一处；切换位置不重置计算器草稿，不读取/切换公司资料。原型仅会话内展示，正式偏好持久化及失败恢复属于 D1。

紧凑布局与自定义税率草案：正面固定按可用高度分配 20 键空间，长解释和结果独立滚动；税率预设与自定义编辑共用一行。自定义请求明确模式和 `custom_rate_percent` 十进制字符串，后端统一转换比例、验证 0—100%/最多四位小数并返回 `user_assumption`；不允许客户端同时提供比例字段。切换模式/修改税率使旧结果和解释失效，空值/非法输入不回退预设。当前原型只演示校验与待重算，生产契约待 D1 实施。

2026-09-10：alpha.2 优化版 1 已完成同源 Mac 构建并发布，内置平台 Python/Java/OFD 组件；离线、包内两页 OFD 和实际正常配置的 ready/页面/monitor 验收通过。隔离 HOME 自动样本未通过，其他平台原生与签名限制仍保留。精确身份、发布状态与来源见[分支记录](../BRANCH_STATUS.md)；后续开发以 main 为准，制品身份由优化批次 Tag 固定。

2026-09-09 Windows portable 完成暂存校验后的目录发布，只对 WinError 5/32/33 最多重试 20 次、累计 1.9 秒；其它错误或持续失败仍停止构建，不生成放行 receipt。

2026-09-09 Windows 启动加固分支基于 main PR #24：host 清除 PYTHONHOME 后创建内置 Python，monitor/worker 继承该环境；spawn 前重置 startup_probe.log 的本次 host PID，创建失败记录 stage=spawn 与系统错误码，后续按原 framing/ownership/gate 顺序执行。配置与业务 API 不变。

2026-09-08：[`v0.3.0-alpha.2` 双平台预览](https://github.com/FallenStudio/InvoiceHub/releases/tag/v0.3.0-alpha.2) 已按所有者确认的验收范围发布。Windows x64 portable ZIP 与 macOS arm64 preview DMG 同源，包含校验和、收据和平台 Python SBOM；Mac 离线核验与实际默认配置验收通过，隔离 HOME 自动烟测仍未通过，未启用安装 updater 或更新 Feed。精确发布身份和限制见[分支与发布记录](../BRANCH_STATUS.md)。




2026-09-07 单据大目录：`GET /api/v1/documents/state` 和保存/删除最近开具目录快速返回及 `index`；加载中的出库列表为空，必须结合 index 区分，不能当零发票。`GET /api/v1/documents/index` 仅读进度；`POST /api/v1/documents/index/resume` 重新核对/继续；`POST /api/v1/documents/index/cancel` 接收 `job_id`，只停止当前匹配 worker，过期返回 `ok=false`。index 包含 `state/phase/processed/total/reused/errors/job_id/running`、PID 及最多十项失败诊断，状态为 idle/running/ready/cancelled/interrupted/failed。

目录访问校验成功时 `supported_count=null`，真实计数由后台 index 统计。页面每 700ms 安静轮询，网络失败提示并重试，暂停不被普通 SSE/刷新重启。完成后读取候选并每页显示 100 项；首页也每页 100 行，统计/搜索/全选保留完整结果。出库预览及导出只重读定位来源并实时校验目录/号码，未就绪返回业务错误；后端关闭结束自身索引，不改变 monitor 语义。

`POST /api/v1/about/links/{link_key}` 只接受 `github/changelog` 固定公开链接键，经现有平台浏览器入口打开；不接受客户端地址，官网仍走当前页包内 `/website/`。

2026-09-07 当前 Desktop 整合：`GET/PUT /api/v1/app-icon` 只接受内置 `website/orange/teal/violet`，设置外观/皮肤页读取列表并选择；owned Tauri 先以私有 Host RPC 应用原生窗口/托盘，成功后写 `app_icon_state.json`，失败不得改写选择。favicon 随页面注入，恢复入口只禁用皮肤，不清除图标。打印 `allow_print_popups` 偏好下次完整启动应用，host 只放行受控打印弹窗；`GET /api/v1/bridge/progress` 提供当前目标同步进度，首页/成本页读取并保留最新请求胜出保护。网站保持包内 `/website/`，GitHub/更新日志通过现有系统浏览器入口打开。

> 公共权威基线：经过审计的单一脱敏根提交；旧私有历史和发布资产不属于公开图。
> 公开仓库的候选树、Git 对象和托管面验证已通过。旧私有历史、标签和资产仍不得上传。
> 当前接口随 [PR #39](../BRANCH_STATUS.md#v120-baseline) 进入 `main`，与[架构总图](../DEVELOPMENT_ARCHITECTURE.md)共用开发和稳定发布基线。Tauri 2 管理宿主和 Host RPC。v1.2.0 只提供手工下载，宿主自动安装关闭。
> 校验规则：精确的当前本地与 GitHub HEAD 以实时 Git 引用和双向差异为准。
> 当前桌面包支持桌面与浏览器模式，Windows BAT 采用浏览器入口。OCR 按需配置，默认关闭。发布范围见[实现状态](../../IMPLEMENTATION_STATUS.md)。历史预览版的收据与验证记录只用于追溯，不能替代当前成品验收。

Tauri L9/P1-Q 只验证一次 development-profile 组装、启动和真实 Cmd-Q 退出流：host 用编译绑定的 manifest/launcher 启动 owned child，child 固定监听 `127.0.0.1:8766`，health/background ready 后加载首页和静态资源。`INVOICE_HUB_DEV_STATE_ROOT` 只对 development host 可用，必须显式、绝对、已存在、canonicalize 后与 bundle/core 和完整 `.app` 容器双向不包含，`Contents` sibling 同样拒绝，且不传给 Python child。clean-commit 样本的前台 Cmd-Q 经自定义菜单触发 `app.exit(0)` 与 `ExitRequested`，随后 shutdown POST 200、`server_state=stopped`、monitor 未运行、host/backend/PID/8766 清理完成；打开的 SSE 连接由既定 `kill + wait` 兜底。外部 AppleScript quit、tray 点击等不是该样本；该流也未调用真实 Feed/安装、原生 picker、browser、单实例或打印，不能推断为任何发布接口已验收。

L10-R/C 定义的 lease、marker、fixed-loopback bridge 和 pure coordinator 已由 L10-D 接入 Host RPC/updater/startup restore，但不增加新的浏览器公开接口：`POST /api/v1/update/install {}` 仍只委托固定 enum。Host 在 startup gate 释放并 manage 后激活 updater、先恢复 runtime marker；install 成功响应 flush 后才放行私有 download+verify -> pause -> install -> relaunch。现有 development/internal-alpha updater-disabled，且尚无真实 Feed、monitor、安装或平台 smoke。

<a id="core-flow"></a>

## 1. 从页面到真值的完整链路

```mermaid
flowchart LR
    Page["HTML 模板"] --> JS["页面 JS / common.js"]
    JS --> HTTP["FastAPI 页面、API、SSE"]
    HTTP --> State["领域服务 state.*（AppState 组装）"]
    State --> Service["monitor / projection / extraction / bookkeeping / skin / update / platform"]
    Service --> File["源发票与 CSV/XLSX/JSON/日志"]
    State --> Repo["SQLiteRepository"]
    Repo --> DB["tasks / events / settings / cache"]
    DB --> SSE["/api/v1/events/stream"]
    SSE --> JS
```

理解接口时要分清三层：`api/app.py` 只负责 HTTP 适配和错误码；`AppState` 负责用例编排和并发保护；提取、投影、monitor、皮肤及平台模块负责具体行为。不要在路由里复制业务算法。

## 2. 页面路由矩阵

[WS-18](../SPONSOR_DONATION_DESIGN.md) 在 `init_db()` 后、启动事件前初始化首次启用时间。关于页按钮发出冒泡事件 `open-sponsor`，与导航咖啡杯共用 `App.vue` 的唯一弹窗。打开和切档仅加载随包图片，不调用外链接口，不生成赞赏事件。导出支持包时过滤首次时间、陪伴与赞赏字段及资源访问日志行。

独立官网 `website/index.html` 可直接打开 HTML，也由 FastAPI 提供 `GET/HEAD /website/` 与 `GET/HEAD /website/{asset_path:path}` 白名单资源；`GET/HEAD /website` 重定向到带尾斜杠的入口，保证相对资源正确解析。设置 About 的 `links.website` 返回 `/website/`，点击时与诊断面板 `/backend` 一并经 `POST /api/v1/settings/open-local-page`（固定 `website|backend` 枚举与回环主机校验）交由系统默认浏览器打开，避免在工作区 `iframe` 或禁普通弹窗的 Tauri WebView 内产生套娃；官网在 localhost 的该路径下将右上角导航改为「返回工作台」，指向 `/workspace/settings#about`（`target="_top"`）。经典 `defer` 脚本只读取合成记录；页面无业务 API、SSE、配置、监控或更新 Feed 请求。筛选、合计、Blob 导出和 dialog 行为仍在当前页面内完成，公网与独立 HTML 保留原导航。

`website.py` 的 17 个资源白名单同时用于 HTTP、Core Build ID、源码快照、Windows portable 和 macOS/Tauri 组装。资源目录跟随实际选定的 `web/` bundle，不能由请求传入本机路径；非白名单返回 404，白名单文件缺失或越界返回脱敏 503，响应 `no-cache`。官网不注入应用皮肤。远端 `WEBSITE_URL` 和 `UPDATE_FEED_URL` 保持原值，本地路径由独立 `LOCAL_WEBSITE_PATH` 表达；设置页更新下载链接经 `POST /api/v1/about/links/releases` 仅允许打开白名单 HTTPS 发行页。官网版本为 `20261224-readiness-1`，公共脚本 `common.js` 与 `workspace-embed.js` 版本为 `20261201-embed-guard-1`，设置页脚本 `page-settings.js` 版本为 `20261201-settings-guard-1`。

官网 `20260905-2` 增加：可见勾选 -> 逐份合成预览（不按家族去重）/同票 PDF 候选（任一缺失则整批阻断）/独立项目明细分组与 TSV。打印流程只播放 CSS 动画，不调用 `window.print()`；dialog 关闭清理演示计时器。单据类型和行数控制只调整当前合成表格；工具区区分 OCR 配置入口、做账本地开发状态与税率换算概念预览。五层票据只响应插画命中区，离开归拢，键盘/触屏切换；动画收敛或屏外/后台停止调度，减少动态效果直接切换构图。

| 路由 | 模板与脚本 | 主要数据接口 | SSE / 特殊规则 | 主要测试 |
|---|---|---|---|---|
| `GET /` | `index.html` + `page-index.js` | settings、invoices、selection-summary、bridge、目录选择/保存 | 监听公共事件；保留未保存目录草稿 | `test_api_contract.py`、`test_frontend_contract.py` |
| `GET /costs` | `costs.html` + `page-costs.js` | preferences、cost-analysis、reference-status、bridge/rebuild、open-summary | 自动事件合并刷新；四个互斥真实表格视图 | 成本 API、成本前端契约 |
| `GET /documents` | `documents.html` + `page-documents.js` | documents/state、preview、defaults、export/status/open、出库目录接口 | 只在相关汇总事件后刷新；目录草稿不被覆盖 | `test_documents.py`、前端契约 |
| `GET /bookkeeping` | `bookkeeping.html` + `page-bookkeeping.js` | setup、profile、catalog、voucher、mapping、migration、batch | 服务端 blockers 是执行真值；W8/W9 页面不开放真实 Safari apply | 做账 API/状态/映射/导出测试 |
| `GET /ocr` | `ocr.html` + `page-ocr.js` | preferences、ocr/service-status、选择器、候选列表、extract-text | core 中只提供禁用态和候选文件浏览 | API/前端静态契约 |
| `GET /consistency` | `consistency.html` + `page-consistency.js` | consistency-report | 可切换只看差异；当前未连接公共 SSE | 分类、API、前端契约 |
| `GET /settings` | `settings.html` + `page-settings.js` | 聚合 settings、preferences、about/update、bridge、documents、skins、costs、OCR、diagnostics、shutdown | 监听公共事件；About 本地加载；支持 `?no_skin=1` | API、更新服务与设置页契约 |
| `GET /skins` | `skins.html` + `page-skins.js` | skins 列表、导入、替换、启用、重置 | 上传体必须是原始 ZIP；不执行包内代码 | 皮肤 API 与前端契约 |
| `GET /backend` | `backend.html` 内联脚本 | health、settings、bridge/status | 不注入皮肤，不进入普通首要导航 | API/前端契约 |
| `GET /invoices/{invoice_key}` | `detail.html` + `page-detail.js` | invoice detail、manual-fields、open-file、open-location | `invoice_key` 是当前汇总位置键，不是长期主键 | 详情与成本拆分 API 测试 |
| `GET /invoices/print/{job_id}` | `invoice_print.html` 内联打印脚本 | print job、逐页 PNG | 不注入活动皮肤；全部图片完成 `load + decode` 和两次渲染帧后调用 `window.print()`；票面跟随实际页框；私有 no-store；macOS 子窗口只允许该同端口受控路径 | 打印服务/前端契约、真实浏览器分页与 macOS 策略测试 |
| `GET /workspace`、`GET /workspace/{client_path:path}` | `web/static/app/index.html`（`frontend/` 的提交构建，Vue 3） | health、settings；首页（`/workspace/`，WS-01 侧栏 + 标签；旧 `/workspace/companies`、`/workspace/directory` 重定向到首页）另消费 `/api/v1/companies*`（§3.5.1；项目名称在侧栏展开公司时才读取 `projects`），写操作包括公司清单增删改、子目录补建确认、项目归属、发票标签与凭证草稿保存 / 导出（同号检查 `same-number` 只读，可跨两家公司；属期文件夹移动须在页面确认；工资社保确认写 申报数据.json），以及经确认的 `PUT /api/v1/settings` 切换监控目录；全局「设置」（`/workspace/settings`，WS-13）已全量原生 Vue 化并完成去代码块化与全模块汇集（零 `iframe`，[设置注册表](../SETTINGS_ARCHITECTURE_DESIGN.md#sections)驱动的单滚动视图，直接消费 `/api/v1/settings*`、`/api/v1/bridge/*`、`/api/v1/documents/state?selection_only=true`、`/api/v1/documents/*`、`/api/v1/skins*`、`/api/v1/app-icon`、`/api/v1/preferences`、`/api/v1/temporary-recognition/settings`、`/api/v1/ocr/*`、`/api/v1/tax-kb/*`、[Agent 管理](#agent-gateway)、`/api/v1/sources*`、`/api/v1/companies`、`/api/v1/diagnostics/*`、`/api/v1/about*`、`/api/v1/update/*`、`/api/v1/server/shutdown` 与 `stores/workspace.ts` 浏览器端界面偏好）；比较与同号检查的“原票”消费 `preview-jobs`（创建、页面、文本、续租）；监控目录的目录标签另消费经典首页同一组勾选接口（`selection-summary`、`preview-jobs` 完整源文件队列、`print-jobs`、`trash-jobs` 预备与确认、单据页入库会话交接）；侧栏置顶、展开与宽度只存浏览器 `localStorage` | 所有客户端路由返回同一外壳，`Cache-Control: no-store`；资源带 `?v=` 内容哈希走 immutable；`include_in_schema=false`，不改变桌面 OpenAPI 握手；构建缺失时 404；复用经典页面活动皮肤首屏注入，`no_skin` 跳过且不重置保存状态；外壳单一 SSE，原生成本台账按版本重读；临时识别共用既有 API | `test_workspace_frontend.py`、`frontend/tests/*.spec.ts` |
| `GET /favicon.ico` | 静态响应 | 无业务数据 | `include_in_schema=false`，但仍属于 FastAPI 路由契约 | API 静态契约 |

API 路由分布：页面、官网、打印页、`/workspace`、health 与桌面握手在 `api/app.py`；其余 `/api/v1` 路由按领域在 `api/routes/*.py`，由 `create_app` 按原注册顺序 `include_router`，因此路径匹配顺序与拆分前一致；共享的来源校验、认证 transcript 与错误映射在 `api/common.py`。

工作区外观另消费既有 `GET /api/v1/skins`、`POST /api/v1/skins/website-dark/enable` 与 `POST /api/v1/skins/reset`（写入 body 为 `{}`）：不生效的 CSS 先加载成功，保存响应身份一致才替换当前 link；失败保留外观，保存未知不重放，卸载取消迟到交接。Vue 色彩别名取同一皮肤变量，切换保留业务 DOM / 草稿 / 勾选；恢复入口固定浅色、不写设置，旧 / 未知深链接与经典导航保留参数。守护为 `appearance.spec.ts`、App 草稿 / 导航与工作区 HTTP 契约。

所有普通页面由 `_template()` 做有限占位替换，不是 Jinja2 模板引擎。活动皮肤由服务端在 `</head>` 前注入；`/backend` 和带 `?no_skin=1` 的请求跳过注入。

普通业务模板还固定引用 `system_controls.html` 与 `system-controls.js`，共用导航右侧的电源入口和唯一关闭弹窗；backend 与打印页不增加该入口。默认样式复用官网 `hi.` 本地字体、黄绿/墨黑/纸白，默认与 `website-dark` 共用品牌布局；其它皮肤保持自身配色。公共 CSS、JS 和对应页面资源版本由所有引用模板及前端契约同步锁定。

品牌名旁的 `appearance_toggle.html` 由固定本地占位替换注入。`appearance.js` 浅色→深色先读取 `/api/v1/skins`，以不激活的 stylesheet 等待资源 load（8 秒超时），再 POST `/api/v1/skins/website-dark/enable`；成功后切换已加载 CSS，不重载页面、不重建业务数据。反向使用 POST `/api/v1/skins/reset`。期间锁定重复点击与同页皮肤动作，失败显示可关闭错误并恢复控件；保存结果未确认不自动重试。`app:skin-applied` 同步图标，`app:appearance-changed` 同步设置和皮肤列表；页内输入草稿/勾选保留。

`active_skin_link` 在 head 内先注入受校验的 skin identity，再加载版本化 CSS，防止暗色换页先闪白。默认“无皮肤”即 White；`website-dark` 为 Dark。`no_skin` 恢复请求不注入皮肤且禁用外观切换，不改写已保存状态；`/backend` 与打印页不增加切换入口。单据白纸和源票面不反色。动效服从 `prefers-reduced-motion`。

`common.js.api` 对真实请求计数，超过 180ms 显示轻量转圈，读取完最后一个响应 JSON 或失败后收回；预览 keep-alive 不参与显示。按钮的 `setBusy` 单独保存原尺寸、DOM 节点与禁用态，只在真实操作中转圈。导航沿用原生点击、下载和浏览器历史，支持 CSS 跨文档过渡，并在 pageshow/pagehide 或取消超时后清理标志。ResizeObserver 将当前顶栏高度交给列表操作栏/设置分类的 sticky top；根元素与 body 的横向裁切使用 clip，避免皮肤改变纵向 sticky 容器。

<a id="http-api"></a>

## 3. HTTP API 总表

### 3.1 健康、设置、偏好与诊断

首页搜索补充（2026-09-07）：`GET /api/v1/invoices` 接受 `search_scope=invoice|filename|all`，非法枚举 422，缺省 all 兼容已有调用者。首页提交 invoice 为默认，重置重新读取表单默认；后端逐字段应用 keyword 后计算 filtered 统计。文件名/全部范围的非空搜索在列表显示转义文件名，筛选无结果使用专门空态。已提交范围沿用现有 generation/SSE 刷新链，旧请求不得覆盖新结果。

| 方法与路径 | AppState 入口 | 主要请求/返回 | 消费者与错误 |
|---|---|---|---|
| `GET /api/v1/health` | `health` | 运行状态、路径/PID、build/API/协议/能力，以及 `product_version/package_id/platform/architecture/package_type` 与 package manifest 状态 | 双平台启动器、设置页、macOS 严格握手；当前健康可先于后台同步完成 |
| `GET /api/v1/about` | `about` | 纯本地返回产品、package、build、`links.website=/website/`、公开仓库链接、`links.sponsor`、只读 `companion`（本地天数与日期，异常为 `null`）和最近更新状态（含只读能力标记 `can_direct_download` / `can_auto_install`） | 设置“关于”；绝不触发网络 I/O |
| `POST /api/v1/about/links/{link_key}` | `open_about_link` | 仅接受 `{}`；支持固定外链键（含 `sponsor`，指向官网 `#sponsor`）及 `releases`（白名单发行页）、`download`（仅当 `update.status=="available"` 时校验当前平台 `artifact.url` 为白名单 `/releases/download/<tag>/<filename>` 后交由系统浏览器下载） | 同源写请求；非法键或无有效可下载资产返回 `400`；浏览器派发失败 `503` |
| `POST /api/v1/update/check` | `check_for_updates` | JSON 只允许布尔 `force`；支持签名全量 Feed、`windows-only` 与无签名双平台 `dual-platform-manual`（`manual.json`），返回 `idle/checking/up_to_date/available/offline/invalid/unsupported`、候选 artifact 及 `can_direct_download`/`can_auto_install` | 同源写请求；线程池执行；URL/主机不可由客户端覆盖；hosted 竞争忙分支直接返回非持久化结果 |
| `POST /api/v1/update/install` | `install_update` | 只接受空 JSON 对象 `{}`；只消费本进程已批准且与 allowlisted Feed 最新版本完全一致的 host candidate | Tauri 配置时要求精确 host origin；host 原子消费 300 秒内完整候选，先 flush `{"ok":true}` 再放行私有 update commit；版本/URL/路径/签名/artifact ID 一律拒绝且不返回；Host RPC/commit 准备失败固定 `503 Update installation unavailable`，不得泄露私有元数据 |
| `GET /api/v1/settings` | `settings` | 主机端口、活动 TargetProfile、普通/成本产物、最近目录、偏好、bridge、诊断路径 | 首页、设置页、backend |
| `PUT /api/v1/settings` | `update_settings` | `{watch_dir}`；有效目录才切换，停止旧 monitor，写配置并触发后台同步 | 首页、设置页；业务失败通常返回 `ok=false` 而非 HTTP 4xx |
| `GET /api/v1/preferences` | `preferences` | 成本显示、路径显示、单据策略、OCR 候选目录、关闭方式、`startup_surface`、`auto_check_updates` 及 `desktop_available` | costs/documents/OCR/settings 与 macOS 壳 |
| `PUT /api/v1/preferences` | `save_preferences` | 允许字段的部分更新 | 强制同源写；非法值 `400`；Windows desktop 返回 `422`；写 `runtime/local_state/preferences.json` |
| `GET /api/v1/diagnostics/summary` | `diagnostic_summary` | 配置、产物、运行态、bridge、事件和日志摘要 | 设置页诊断 |
| `GET /api/v1/diagnostics/config-health` | `config_health` | 路径槽位、目录和配置健康项 | 设置页诊断 |
| `POST /api/v1/diagnostics/support-package` | `export_support_package` | 支持包路径、大小和清单 | 设置页；不含源发票或投影正文 |
| `POST /api/v1/settings/validate-watch-dir` | `validate_watch_dir` | `{watch_dir}` -> `can_monitor/summary/format_counts` 等 | 首页、设置页；只检查，不保存 |
| `POST /api/v1/settings/pick-watch-dir` | `pick_watch_dir` | 原生选择器结果 | 首页、设置页；返回值只是待保存草稿 |
| `POST /api/v1/settings/recent-watch-dirs/remove` | `remove_recent_watch_dir` | `{watch_dir}` -> 最近目录 | 不允许删除当前活动项；结果由页面提示 |
| `POST /api/v1/settings/rename-invoice-files` | `rename_invoice_files` | 任务、扫描/重命名/跳过统计和逐文件结果 | 设置页；内部任务记入 SQLite，算法见数据专题 |

### 3.2 发票列表、预览、打印、详情与选择合计

| 方法与路径 | AppState 入口 | 主要请求/返回 | 消费者与错误 |
|---|---|---|---|
| `GET /api/v1/invoices` | `list_invoices` | 查询筛选及可选 `page/page_size/date_sort`；返回 `items/count/stats/snapshot/target_id/watch_dir` | 首页；page 从 1 起，page_size 1—200；省略 page 保留完整正式结果 |
| `POST /api/v1/invoices/selection-summary` | `invoice_selection_summary` | `{items:[{invoice_key,source_path}]}`；返回去重张数、三项金额和成本拆分 | 首页弹窗；JSON/字段错误 `400`，过期选择 `409` |
| `POST /api/v1/invoices/preview-jobs` | `prepare_invoice_preview` | `{items:[{invoice_key,source_path}]}`；返回短期 job、按所选顺序的文件元数据和页面/text URL | 首页预览；选择过期 `409`，渲染/来源问题返回结构化 `4xx/503`，响应 no-store |
| `POST /api/v1/invoices/preview-jobs/{job_id}/keep-alive` | `keep_invoice_preview_alive` | 轻量刷新预览 job 的 15 分钟闲置截止时间；返回 `job_id/expires_at/idle_timeout_seconds` | 只在预览弹窗打开期间调用；已过期 `410`、后端重启后未知 job `404`，响应 no-store |
| `GET /api/v1/invoices/preview-jobs/{job_id}/files/{file_number}/pages/{page_number}` | `invoice_preview_page` | 返回分页 `image/png` 与尺寸/方向头 | 只读取本 job 文件；过期 `410`、页不存在 `404`，响应 no-store |
| `GET /api/v1/invoices/preview-jobs/{job_id}/files/{file_number}/text` | `invoice_preview_text` | 返回 XML 受限纯文本与编码/截断头 | 只用于 text 类型；不解析或执行 XML 内容 |
| `POST /api/v1/invoices/preview-jobs/{job_id}/files/{file_number}/open-file` | `open_invoice_preview_file` | 打开 job 内的受控源文件 | 路径必须仍在当前 `watch_dir`；不能传任意本机路径 |
| `POST /api/v1/invoices/preview-jobs/{job_id}/files/{file_number}/open-location` | `open_invoice_preview_location` | 打开 job 内源文件所在目录 | 同样复核当前目录边界 |
| `POST /api/v1/invoices/print-jobs` | `prepare_invoice_print` | `{items:[{invoice_key,source_path}]}`；返回短期打印 job、同票收敛和分页元数据 | 首页批量打印；只接受可打印 PDF，过期选择 `409`，不可打印/容量问题返回结构化错误 |
| `GET /api/v1/invoices/print-jobs/{job_id}/pages/{page_number}` | `invoice_print_page` | 返回打印页 `image/png` | print 模板和 macOS 打印子窗口；job/页不存在或过期明确失败，响应 no-store |
| `GET /api/v1/invoices/{invoice_key}` | `invoice_detail` | 票头、可编辑字段、源文件状态、一致性和本票成本拆分 | 详情页；位置不存在 `404` |
| `PATCH /api/v1/invoices/{invoice_key}/manual-fields` | `update_manual_fields` | 仅 `销售方/开票金额/发票号码` | 详情页；不存在 `404`，解析 JSON 后在线程池写手改状态和 CSV/XLSX |
| `POST /api/v1/invoices/{invoice_key}/open-file` | `open_invoice_file` | 打开源文件，返回文件信息 | 首页/详情；不存在 `404` |
| `POST /api/v1/invoices/{invoice_key}/open-location` | `open_invoice_location` | 打开源文件所在目录 | 详情；不存在 `404` |

`invoice_key` 当前来自汇总行下标。它只能和 `source_path` 一起用于短期页面选择；列表重建后不能把旧位置键当成同一张票。

selection-summary 路由异步解析 JSON，随后将同步 `state.selection.invoice_selection_summary()` 卸载到 Starlette 线程池。该方法会读取普通汇总、手改状态和当前成本 CSV 并执行聚合；不得再放回事件循环直接执行，否则文件 I/O 阻塞时 health 也无法调度。

同样，`manual-fields` 在 JSON 解析后在线程池执行。其写入与当前 profile 的 monitor 写锁串行化；若写入期间活动 profile 已切换，旧目录的手改真值可以完成，但不能清新目录缓存或发送新目录的刷新事件。

preview 和 print 都以短期内存 job 输出，不能把 PNG、XML 文本或打印页写进 SQLite。preview 保留每条选中源文件的顺序，print 才按同票家族收敛；所有 job 创建先复核短期选择身份，随后每个打开动作再核验路径仍处于当前 `watch_dir`。预览的 15 分钟是闲置超时：分页、文本、受控打开和 keep-alive 成功时都滑动刷新；弹窗打开期间按超时的三分之一定时续租，回到前台时立即检查。定时器节流、后端重启或容量回收导致 `404/410` 时，页面使用打开弹窗时的勾选快照自动重建，尽量保留当前文件和页码；关闭弹窗即停止续租。目录切换和源文件签名变化仍阻断旧 job，不能被自动恢复绕过。预览/打印页、文本和打印 HTML 均设置 `no-store`，不允许缓存包含业务票面的响应。

### 3.3 成本分析

| 方法与路径 | AppState 入口 | 主要请求/返回 | 消费者与错误 |
|---|---|---|---|
| `GET /api/v1/cost-analysis` | `cost_snapshot` | 必含 watch/source/target、成本三路径、items/project_summary/invoice_reference/checks、状态统计、兼容 `reference_markup_rate`、`reference_tax_profile`、`item_catalog`、`reference_exclusions`、`outbound_summary`、`sync`；`invoice_reference` 行另含 `reference_cost_unit_price/reference_cost_basis/reference_cost_note/reference_cost_basis_text` 、来源发票 `sources[]{id,invoice_number,source,seller,invoice_date,quantity,amount}`、品目表 `member_keys/merge_note/reference_output_tax_rate/reference_output_tax_rate_percent` 与销项比对 `outbound_quantity/outbound_amount/outbound_unit_price/outbound_invoice_count/actual_markup_rate/actual_markup_text/outbound_compare/outbound_compare_text/outbound_suggested_quantity`，`average_unit_price` 仍是纯不含税库存均价 | 兼容完整读取与设置页；在线程池读取，旧 schema 修复受 profile 写锁保护 |
| `GET /api/v1/cost-analysis/view` | `cost_view` | `view=details/project/reference/checks`，page/page_size，可选 revision；返回当前标签行、全局 counts/stats、revision/provisional/editable/updating；临时 / 空快照的 `sync.review_count`、`sync.not_parsed_count` 为 null（未统计，不是 0） | 成本页；每页最多 200，旧 revision 返回 409；繁忙时读取缓存而不等待整轮汇总 |
| `POST /api/v1/cost-analysis/reference-status` | `save_cost_reference_status` | `{items:[{key,invoiced_quantity,reference_markup_rate_percent,reference_markup_locked}], tax_profile?:{taxpayer_type,output_tax_rate_percent}, item_catalog?:{items:{原名称:{standard_name,type,output_tax_rate_percent}}}, reference_exclusions?:{keys:[reference_key], invoices:[invoice:号码\|source:文件名]}}` | 成本页；JSON 解析后在线程池写状态 JSON/工作簿，非法/超量数量、加价率或税务设置（类型不在 general/small_scale、税率不在 [0,100)）、品目表（类型不在 goods/expense/fixed_asset、标准名称超 60 字、税率非法）或移除清单（键不是 40 位十六进制、发票标识非法）`400`；不带 `tax_profile` / `item_catalog` 时保留已保存设置；带 `item_catalog` 时先迁移已保存的已开状态 |
| `POST /api/v1/cost-analysis/open-summary` | `open_cost_summary` | 打开当前 `watch_dir/成本发票汇总.xlsx` | 成本页；缺失时返回结构化失败 |

`cost_snapshot` 的 schema 自愈和 `reference-status` 的状态/工作簿写入都使用所捕获 `TargetProfile` 的 monitor 写锁。完成前若活动 profile 改变，只保留旧 profile 自己的落盘结果，不清当前缓存且不发送当前 profile 的事件；这两条文件 I/O 路径不能在事件循环中等待锁。

2026-10-09：成本页面保存额外携带 `target_id/revision`，服务端在原写锁内核对完整快照，过期拒绝（400）；旧消费者省略时保持原契约。页面草稿与勾选跨页保留，遇到代际改变保留草稿并要求重新核对，不静默应用到新结果。复制按当前标签逐页读取同一 revision，并核对 target；不缩小为当前页。`snapshot.provisional` 的首页列表与成本 `provisional` 明细只供查看，失败/终止保持提示；正式 CSV/完整快照就绪后切换。成本首次缓存聚合及初次源文件解析仍有成本，分页不宣称消除全部等待。

### 3.4 单据

| 方法与路径 | AppState 入口 | 主要请求/返回 | 错误/消费者 |
|---|---|---|---|
| `GET /api/v1/documents/state` | `document_state` | 入/出库可选发票、目录、最近目录、默认值；可选 selection_only/revalidate | selection_only 仅返回配置/目录身份及空候选，不启动索引；进度刷新 revalidate=false |
| `POST /api/v1/documents/pick-outbound-dir` | `pick_outbound_invoice_dir` | 原生选择器结果 | 仅生成待保存草稿 |
| `POST /api/v1/documents/validate-outbound-dir` | `validate_outbound_invoice_dir` | `{outbound_invoice_dir}` -> 可读性、格式统计和 warning | 单据页/macOS bridge；只检查，不保存 |
| `PUT /api/v1/documents/outbound-dir` | `update_outbound_invoice_dir` | `{outbound_invoice_dir}` | 保存出库发票来源目录 |
| `POST /api/v1/documents/recent-outbound-dirs/remove` | `remove_recent_outbound_invoice_dir` | 删除历史目录记忆 | 当前目录受到保护 |
| `PUT /api/v1/documents/defaults` | `save_document_defaults` | 入库/出库允许字段 | 写 `runtime/local_state/documents/defaults.json` |
| `GET /api/v1/documents/inbound/preview` | `document_inbound_preview` | 查询 `invoice_number`；返回逐明细预览和合计 | 无票 `404`，预览规则错误 `400` |
| `POST /api/v1/documents/inbound/selection` | `document_inbound_selection` | `{target_id,items:[{invoice_key,source_path}]}`，最多 1000 条；按同票家族返回 ready、原因、明细/金额、文件状态与逐票 selection | 只读成本 CSV；格式 `400`、过期/越界/缺源文件 `409` |
| `POST /api/v1/documents/inbound/export-status` | `inbound_document_export_status` | `{invoice_number}` | 返回存在、占用、目标/文件夹路径；`404/400` |
| `POST /api/v1/documents/inbound/export` | `export_inbound_document` | `{invoice_number,defaults,mode,selection?}`；传统 `mode=copy` 保留；批量携带 selection 且 mode 仅 skip_existing/copy_existing | 同一目标锁内重验选择到写出；`404/400/409`；占用以 `ok=false` 返回 |
| `POST /api/v1/documents/inbound/open` | `open_inbound_document` | `{invoice_number}` | 只打开受控目录内已导出文件；`404/400` |
| `POST /api/v1/documents/inbound/open-location` | `open_inbound_document_location` | `{invoice_number}` | 只打开受控目录；`404/400` |
| `GET /api/v1/documents/outbound/preview` | `document_outbound_preview` | 查询 `invoice_number`；解析出库发票明细 | 无票 `404`，目录/解析规则错误 `400` |
| `POST /api/v1/documents/outbound/export-status` | `outbound_document_export_status` | `{invoice_number}` | 与入库同语义，根目录改为 `outbound_invoice_dir/出库单` |
| `POST /api/v1/documents/outbound/export` | `export_outbound_document` | `{invoice_number,defaults,mode}` | `404/400`；原子写 Excel |
| `POST /api/v1/documents/outbound/open` | `open_outbound_document` | `{invoice_number}` | 只打开受控目录内文件 |
| `POST /api/v1/documents/outbound/open-location` | `open_outbound_document_location` | `{invoice_number}` | 只打开受控目录 |

首页 `>>` 的“批量开具入库单”通过同标签页 sessionStorage 传递 30 分钟内的勾选草稿，再进入 `/documents?batch=inbound`；URL 不含源路径，`no_skin=1` 保留。单据页只读核对后由用户明确批量导出，每张请求在工作线程执行并返回结果；停止只阻止剩余任务，当前请求仍收尾。缺成本明细/明细冲突逐票展示；断网或服务端 5xx 标为结果未确认并停止队列，同次页面重新核对不会自动重试该票。目标切换使队列失效，已确认导出或跳过的记录保持终态。

2026-10-09：普通索引先发布 `inbound_ready`，出库在首条与后续有界时间间隔发布候选，`index.revision` 变化触发页面更新；运行中的候选可临时预览但导出返回 400，ready 后自动重建所选预览。首页批量入口先用 selection_only 和已有 selection API，只处理勾选票；用户点刷新列表或出库标签才恢复完整索引。export-status 只复用签名有效的目标文件名信息，正式导出仍执行原身份/路径和明细校验。

入/出库预览新增模板 `layout`，网页通过 colgroup 使用真实列宽和最低明细行数。预览请求按递增序号防止迟到响应覆盖新选择。大写金额与工作簿共用无“人民币”前缀的结果；动态行高、合并范围与实际打印范围见数据算法第 10 节。

### 3.4.1 Tauri 私有握手与原生选择器

2026-09-09 当前源码的启动顺序：固定端口检查 → spawn → 有界重试（检查 child 存活，单轮共享 5 秒总预算、整体 20 秒）→ proof/health/首页/OpenAPI → 偏好 → fresh ownership 重验 → arm → tray → surface → release gate/manage。`local_http.rs` 按 Content-Length、无正文状态或 chunked 完成响应；仅 close-delimited 响应等待正常 EOF，截断/reset 前未完整的响应继续失败。普通探针总响应 128 KiB、`/openapi.json` 握手独立 1 MiB、响应头 16 KiB，私有字段不进错误信息。

`runtime/startup_probe.log` 每次初始握手覆盖写入 host_pid/backend_pid/attempts/elapsed_ms/child_before_cleanup，后续追加 preferences/ownership 阶段。错误仅包含固定接口、阶段、字节计数、状态码与系统错误码；诊断提示同时给出 stdout/stderr 路径。该日志与失败清理后的监听观察都只是诊断，不参与授权。

`--browser/--desktop` 只覆盖当前进程，冲突退出 64；已有进程的第二实例仍唤回已有 surface，需完整退出后才生效。Windows 桌面窗口创建失败可通过原生 Yes/No 确认改用浏览器，`--no-startup-dialog` 不弹窗。确认后重新验证 child、fresh proof 与完整 identity/首页/OpenAPI，成功才打开固定 origin，托盘/单实例随后按实际 Browser surface 工作。后端握手失败、取消或浏览器打开失败均不能留下未经验证的可用状态，沿用既有清理；不改偏好、不自动重启或重新导入数据。该能力处理窗口创建错误，不承诺捕获 WebView 建好后的白屏或运行中崩溃。

2026-09-07 当前语义：Windows Tauri 支持 desktop/browser，非 Tauri BAT/core 仍禁用 desktop。保存偏好不切换当前 host 的 `StartupSurface`，完整退出再启动才生效。页面结束 owned backend 后，watcher 原子撤销授权、使 lifecycle 失效并请求 host 退出释放单实例；host 主动退出先撤销 ownership，避免重入。下方早期 source-only 记录不替代当日 Windows ZIP 验收。

Portable builder 从干净工作区快照复制共享核心、Web 与官网精确白名单，编译绑定 manifest 后生成 GUI host ZIP、逐文件 SHA 和 receipt；不含本机 config/runtime/业务文件。皮肤更新仍由动态模板注入内容版本 URL，恢复入口跳过皮肤。Ink Pulse 单据 HTML 预览保留用户要求的深色，导出与源票面内容不变。

这不是新的浏览器公开能力。未来 bundle 的 Rust host 在创建 WebView 前，先以固定
`127.0.0.1:8766` 启动自己的 backend child，并向仅该 child 知道的 256 位 secret
提出新 challenge。`GET /api/v1/internal/desktop-host-proof` 不进入 OpenAPI；它只在
secret 已捕获到 app state 且 challenge 是合法 64 位小写 hex 时返回 `204` 和
`X-InvoiceHub-Desktop-Host-Response: HMAC-SHA256(secret, challenge)`。Host 在本地以
常量时间验签，然后复核 child PID、manifest identity、`/` 和 OpenAPI 路径加方法；
读取不受信任的 `startup_surface` 偏好后，host 必须再次使用新的 challenge/HMAC 和同一
identity 检查确认 child 仍被拥有，才 arm 授权或创建 surface。未知监听者永远不会收到 secret
或 WebView。

五个单路径 picker route 只把选择结果交回相应服务的待保存 / 待登记草稿流程：

| 路径 | Tauri host mode 的额外边界 |
|---|---|
| `POST /api/v1/settings/pick-watch-dir` | 必须精确 `Origin: http://127.0.0.1:8766` |
| `POST /api/v1/companies/pick-directory` | 同一精确 origin；只接受空 body / `{}`，只返回待登记路径 |
| `POST /api/v1/documents/pick-outbound-dir` | 必须精确 `Origin: http://127.0.0.1:8766` |
| `POST /api/v1/ocr/pick-file` | 必须精确 `Origin: http://127.0.0.1:8766` |
| `POST /api/v1/ocr/pick-folder` | 必须精确 `Origin: http://127.0.0.1:8766` |

在非 Tauri mode，它们保留既有同源写入检查。Tauri host 只将 token 传给其直接启动的
Python backend；backend 启动时捕获 token 并从 descendant 环境清除。该 Python client 的单路径 picker 面只将五种固定单路径 picker enum（另有临时识别多选 `pick_temporary_files`）
发送到随机 loopback Host RPC listener，更新面独立地只允许 `update_check` / `update_install` 两个固定 enum；token 不会经过页面、
Tauri command/event、API 响应或日志；Rust dialog 最多等待 120 秒，Python 以 125 秒预算保留响应余量。
Host RPC 失败统一变为不含 token、URL 或 secret 的 `503 Native picker unavailable`；非
Tauri 的既有 Tk 行为不变；公司选择新增 125 秒子进程总时限，失败与超时同样脱敏 503。授权先在 handshake 后 arm，backend child 退出后由 100 ms 有界
Rust liveness watcher 撤销，watcher 不能重新授权已退出 child。握手完成后 host 才读取
`GET /api/v1/preferences` 的严格 `{ok, preferences.startup_surface,
allowed.desktop_available}` 形状并重新证明 ownership：desktop 创建空 IPC WebView，browser
只由 host-only opener 打开固定 localhost origin；托盘和第二实例重开同一 surface，desktop
close 只隐藏窗口且不会调用 monitor stop。当前这条流程只做 source/contract verification，
尚未打开真实 native picker、浏览器、托盘或窗口。

`BackendHost` 在 Tauri `setup` 内先保持为局部 owned child：tray 或已选 desktop/browser
surface 的任一可失败初始化失败时，host 必须在返回原 setup error 前调用同一结构化
`keep_monitor` shutdown，并在失败或超时时以 `kill + wait` 清理 child；若仍不能确认 child
退出，setup 保持阻塞并重试，child mutex 或 `try_wait` 错误也不得被当作退出，只有确认退出后才可返回原 setup error。只有全部初始化成功后
才可以 `app.manage` backend 与 `startup_surface`。setup error 不经过正常 `ExitRequested`，因此
不得依赖 exit handler 或 `Drop` 承担这一路径的清理。

macOS 应用菜单的 Quit 是自定义普通菜单项，显式绑定 `CmdOrCtrl+Q`；它与托盘 Quit
只调用同一个 `app.exit(0)` 请求。不得使用会绑定 Cocoa `terminate:` 的 predefined
Quit，因为该路径和外部 AppleScript quit 都可能绕过 Tauri `ExitRequested`。Host 收到
`ExitRequested` 后，才调用结构化 `keep_monitor` shutdown；失败或超时后显式
`kill + wait` owned child，无法确认退出则 `prevent_exit`。Force Quit、SIGKILL、注销和
断电不属于这一有序退出协议。

### 3.4.2 Tauri L10-D authenticated recovery/update runtime

L10-D 复用 L10-R/C 的 lease、marker、fixed-loopback bridge 和 pure coordinator，不新增浏览器
公开 API 或 Host RPC 命令：

- `BackendHost` 私有保留启动 Python 使用的 32-byte ownership secret。每个 recovery 请求使用
  fresh 64 字符小写十六进制 challenge，并对 domain/method/path/challenge/空 body SHA-256 做
  HMAC-SHA256；Python 要求完整认证头、`Content-Length: 0`、无 transfer-encoding，并用 128 项
  进程内有界集合拒绝 replay。响应 proof 再绑定相同 method/path/challenge、HTTP status 和精确 body
  SHA-256；Rust 要求恰好一个 proof 并常量时间验证。普通未认证 bridge 页面调用保持原行为。
- Updater-disabled profile 的 runtime 固定 inert。Enabled profile 只有在 setup surface 成功、startup
  gate 释放、`BackendHost` 已 manage 后才从 `expected_identity.runtime_dir` 打开平台 marker store，
  并先调用 authenticated `restore_owned_monitor`。恢复只有 `running && ready` 才清 marker；失败保留
  marker、backend/WebUI 与诊断，同时把 updater 固定为 failed。
- `update_check` 保留完整 cloneable `Update`，内部 artifact ID 由
  version/target/download URL/signature 的域分隔 SHA-256 transcript 产生；Web 只接收版本。
  `update_install` 原子消费 fresh candidate 并 reserve runtime，启动 execute/cancel latch 阻塞的私有
  worker；精确 `{"ok":true}` 写入并 flush 后才发送 execute。writer/spawn/latch loss 进入
  `CommitLost`，worker 不运行下载、marker、monitor 或 installer；reserved/executing 时拒绝并发操作
  与普通 Quit。
- 私有 worker 调用锁定 Tauri `Update::download` 完成内置签名验证，再由 `UpdateCoordinator` 执行
  pause -> `Update::install` -> relaunch；pause/install/relaunch 失败保留 primary 与 restore attempt。
  Windows 的 updater `on_before_exit` 先调用 managed backend 的 structured shutdown/terminate，无法
  确认终止则非零退出且不启动 installer。macOS 安装返回后先停 backend、标记 relaunch prepared，
  再 `request_restart()`；对应 `ExitRequested` 才跳过重复 shutdown。
- marker store 继续遵守 Unix descriptor-pinned/no-follow/flock/directory-sync 与 Windows
  handle-relative/no-reparse 边界。最小 Windows store 交叉编译是历史 source 证据；完整 Tauri Windows
  target 与真实 Windows runtime 仍未验证。

上述接线只证明源码顺序与 contract。现有 development/internal-alpha updater-disabled；没有运行
产品进程、真实 Feed、monitor、下载、安装、重启、制品、签名或发布。

### 3.5 业务资料夹与做账

| 方法与路径 | AppState/服务入口 | 当前语义 | 错误与安全边界 |
|---|---|---|---|
| `GET /api/v1/business-dossier` | `business_dossier` | 返回当前公司资料夹、扫描目录、常用子目录、成本产物链接和 `scan` 元数据 | 单次有界扫描最多 4,000 个目录项或 1.25 秒；不跟随符号链接；迭代 `OSError` 返回 `unreadable_entries`，`scan.complete=false` 时统计/目录文件数是已累计下界，且不改变活动 `watch_dir` |
| `POST /api/v1/business-dossier/open` | `open_business_dossier` | 打开当前业务资料夹或 watch_dir 内受控路径 | 同步目录工作经线程池执行；越界、缺失或不可打开时结构化失败 |
| `POST /api/v1/bookkeeping/generate` | `bookkeeping_generate` | 从当前公司资料和投影确定性生成/重算凭证草稿 | 不自动审批、迁移或导出 |
| `GET /api/v1/bookkeeping/setup` | `bookkeeping_setup` | profile、目录绑定、迁移与 readiness 汇总 | 绑定不一致时 fail closed |
| `PUT /api/v1/bookkeeping/profile` | `save_bookkeeping_profile` | 保存账套环境与稳定身份绑定 | 复核 company/ledger/catalog SHA |
| `GET /api/v1/bookkeeping/accounts` | `bookkeeping_accounts` | 当前科目表 | 只读公司资料夹真值 |
| `GET /api/v1/bookkeeping/aux-values` | `bookkeeping_aux_values` | 当前辅助核算档案 | 只读公司资料夹真值 |
| `GET /api/v1/bookkeeping/vouchers` | `bookkeeping_vouchers` | 凭证列表、revision、审批和 blockers | 客户端状态不能替代 validator |
| `POST /api/v1/bookkeeping/vouchers/{voucher_key}/review` | `bookkeeping_voucher_review` | 按当前 revision 复核单张提案 | 过期/不可执行返回结构化 blockers |
| `PUT /api/v1/bookkeeping/vouchers/{voucher_key}/decision` | `save_bookkeeping_decision` | 保存 W9 业务、税务、付款、项目和科目决定 | 资源级 CAS；同 posting key 产生新 revision |
| `GET /api/v1/bookkeeping/mapping-rules` | `bookkeeping_mapping_rules` | 当前映射规则与 resolver 状态 | manual/ai_confirmed 来源可见 |
| `POST /api/v1/bookkeeping/mapping-rules/preview` | `preview_bookkeeping_mapping_rules` | 零写影响预览 | 绑定来源投影和资源 revision |
| `POST /api/v1/bookkeeping/mapping-rules` | `save_bookkeeping_mapping_rules` | 保存后只定向重算语义变化项目 | 不静默覆盖人工规则 |
| `POST /api/v1/bookkeeping/mapping-migration/preview` | `preview_mapping_migration` | v1 到 v2 确定性预览 hash | 不写状态 |
| `POST /api/v1/bookkeeping/mapping-migration/apply` | `apply_mapping_migration` | 同一写锁内重验并迁移映射 | 要求 source/preview/revision/binding/backup SHA |
| `POST /api/v1/bookkeeping/recompute` | `recompute_bookkeeping` | 显式重算指定凭证 | 相同 proposal 不改文件、不重置 blocked/rejected |
| `POST /api/v1/bookkeeping/export-import-file` | `export_bookkeeping_import_file` | 生成不可变 batch manifest 与 XLSX | 单账套、单期间、精确 item/revision/store revision |
| `GET /api/v1/bookkeeping/export-status` | `bookkeeping_export_status` | 查询批次与授权状态 | 文件或绑定事实变化使授权失效 |
| `POST /api/v1/bookkeeping/migration/preview` | `preview_bookkeeping_migration` | 凭证状态 v1 到 v2 预览 | 不自动迁移 |
| `POST /api/v1/bookkeeping/migration/apply` | `apply_bookkeeping_migration` | 显式 confirm、源 SHA 和 preview hash 绑定迁移 | 保留审批/导出/冲突项，revision 单调增加 |
| `POST /api/v1/bookkeeping/import-batches/{batch_id}/dry-run` | `dry_run_import_batch` | batch-bound W8 dry-run | 不执行真实 Safari apply |
| `POST /api/v1/bookkeeping/import-batches/{batch_id}/begin` | `begin_import_batch` | exported -> importing | 绑定 manifest 和当前授权 |
| `POST /api/v1/bookkeeping/import-batches/{batch_id}/finalize` | `finalize_import_batch` | 按 observation hash 幂等整批回写 | success/failed/unknown 证据严格互斥 |
| `PATCH /api/v1/bookkeeping/import-result` | 废弃路由 | 固定 HTTP 410 `BATCH_FINALIZE_REQUIRED` | 禁止逐张绕过 batch finalize |
| `GET /api/v1/bookkeeping/state` | `bookkeeping_state` | 公司、store revision、草稿和批次总览 | 页面只读后再发显式动作 |

### 3.5.1 银行流水底稿命令行（2026-10-02，无 HTTP 路由）

写出银行流水底稿使用命令行。工作区通过 `/bank/transactions` 只读核对逐笔流水和回单，不生成底稿。

```text
python -m invoice_hub.bank <对账单/回单 PDF 或目录...> [--out 目录] [--from YYYY-MM] [--to YYYY-MM]
    [--book-balance 金额 --book-date YYYY-MM-DD] [--sales-invoices 销项发票目录]
    [--invoice-csv 发票明细.csv ...] [--customer 名称 ...] [--supplier 名称 ...]
    [--sensitive-term 词 ...] [--no-redacted]
```

| 退出码 | 含义 |
|---|---|
| 0 | 私有底稿已写出；未加 `--no-redacted` 时脱敏底稿也已写出且泄漏扫描通过 |
| 2 | 参数错误（账面余额与日期须成对）、找不到可识别对账单、发票明细 CSV 缺列 |
| 3 | 脱敏泄漏扫描命中，本次不写任何底稿 |

```mermaid
flowchart LR
    PDF["对账单/回单 PDF（只读）"] --> Discover["discover：按内容识别版式"]
    Discover --> Adapter["boc 适配器 → 标准记录"]
    Adapter --> Checks["checks：余额/合计/断档/账面差额/重复"]
    Adapter --> Match["matching：流水号+金额 → 日期+金额+方向"]
    Match --> Classify["classify：角色 + 建议分录"]
    Directory["往来单位.json（人工优先）"] --> Classify
    Checks --> Build["build_tables（同一构建函数）"]
    Classify --> Build
    Build -->|RedactedView| Scan{"泄漏扫描"}
    Scan -->|通过| Redacted["脱敏/ 底稿 + 报告"]
    Scan -->|命中| Stop["退出码 3，不写出"]
    Build -->|PrivateView| Private["私有底稿 + 往来单位.json"]
```

顺序约束：先解析全部对账单得到本公司账号，再解析回单判断收付方向；脱敏表先构建并扫描通过，才写私有底稿和脱敏底稿，避免留下“私有已更新、脱敏失败”的半套产物。

### 3.5.2 参考凭证草稿命令行（2026-10-10，无 HTTP 路由）

```text
python -m invoice_hub.bank.voucher_cli draft  --company <公司资料夹> --from YYYY-MM --to YYYY-MM [--bank 目录] [--out 目录] [--month-end] [--ledger 科目表.json] [--booked 序时账.txt ...]
python -m invoice_hub.bank.voucher_cli export --company <公司资料夹> [--draft 审核表] [--out 目录] [--voucher-type 记] [--allow-reexport] [--ledger 科目表.json] [--after YYYY-MM:NNN ...] --preparer 制单人
```

| 命令 | 退出码 |
|---|---|
| draft | 0 已生成审核表（首次同时生成 `申报数据.json` 模板）；2 缺科目表、发票明细、对账单或参数错误 |
| export | 0 无校验错误（可能没有可导出的凭证）；1 有凭证未通过校验，相关月份整月未导出；2 找不到审核表或输入错误 |

`--ledger`：在捷锐新建科目后，指向 `做账草稿/账套读回/` 下的科目表读回快照（结构同 `凭证/科目表.json`）；只读，不回写 `凭证/`，draft 与 export 须用同一份。

`--booked`：已入账月份的捷锐“序时账”复制文本（9 列制表符分隔：日期、凭证号、摘要、科目编码、科目名称、数量、外币、借方、贷方），可多次指定；这些月份只补记漏掉的银行流水。draft 在终端逐月打印银行核对结论，并列出补记、账有银无与未生成凭证的流水。

流程：draft 生成审核表 → 会计人员先看“月度核对”“银行对账”，再按“待补科目”在捷锐补建科目/供应商、补填 `申报数据.json` 后重跑 draft → 在审核表中修改并选“通过” → export 生成按月导入文件并更新习惯 → 会计人员在捷锐手工导入（首次只导入一张核对）。

### 3.5.3 公司清单、按公司只读目录与发票账簿（WS-07 第 1—3 步）

公司清单存于 `runtime/local_state/companies.json`（schema v1，见数据算法 §4.8），由 `state.companies`（`services/company_registry.py::CompanyRegistryService`）读写。它与单目录设置分开：任何清单操作都不改变活动 `watch_dir`、TargetProfile 或 monitor；没有清单文件时列表为空、`revision=0`，且读取不会创建文件。写请求经同源校验，并携带清单 `revision`（CAS）。

| 方法与路径 | 服务入口 | 当前语义 | 错误与安全边界 |
|---|---|---|---|
| `GET /api/v1/companies` | `list_companies` | 全部公司、六个标准子目录状态（`present/missing/not_directory/outside_root/unreadable/root_unavailable`）、当前纳税人类型、`monitored`/`monitored_subdir_key` 与 `monitored_company_id` | 只做 stat，不递归扫描；清单损坏返回 409 `COMPANY_REGISTRY_CORRUPT` |
| `POST /api/v1/companies` | `create_company` | 登记公司：名称、资料夹根、可选子目录映射与纳税人身份；未给出的子目录按标准名 → 唯一命中提示词 → 标准名（待创建）推断，返回 `subdir_sources` | 根须是已存在文件夹，不得与已登记公司重复或嵌套；名称不区分大小写唯一；最多 200 家 |
| `POST /api/v1/companies/pick-directory` | `companies.pick_directory` | 空 body / `{}`；`selected/path/requires_save`，取消不带旧路径 | 同源写校验；host mode 精确 origin，`pick_company_directory` 固定 enum；不写清单或设置，失败 / 超时脱敏 503 |
| `POST /api/v1/companies/setup-jobs` | `companies.setup.plan` | `revision/name/parent_dir/folder_name/subdirs/taxpayer_periods`；返回 `job_id/plan_hash/root_path/items/state`，只写 runtime 计划 | 根必须不存在，父目录已存在；拒绝重叠、非法 Windows 名；计划 5 分钟有效 |
| `POST /api/v1/companies/setup-jobs/{job_id}/confirm` | `companies.setup.confirm` | `confirm=true + plan_hash`；返回创建结果与完成时的 company | 先重验再持久化排他意图，mkdir 后登记；失败保留空目录，重复 / 未决请求只返回现有结果 |
| `GET /api/v1/companies/setup-jobs/{job_id}` | `companies.setup.get` | 只读 `prepared/completed/failed/unknown`、已创建目录与诊断 | 崩溃 / 登记观察未确认不能回退为 prepared 或自动重放；损坏日志保留且 409 |
| `GET /api/v1/companies/{company_id}` | `get_company` | 单家公司当前状态 | 不存在返回 404 `COMPANY_NOT_FOUND` |
| `PATCH /api/v1/companies/{company_id}` | `update_company` | 改名称/根/纳税人身份（整体替换）/子目录映射（按键合并） | 值未变化时不写文件、不递增 revision |
| `DELETE /api/v1/companies/{company_id}?revision=N` | `delete_company` | 只删清单条目，返回 `files_touched=0` | 不删除、移动或改写公司资料夹内任何文件 |
| `GET /api/v1/companies/{company_id}/subdirs/plan` | `subdir_plan` | 补建预览：逐项 `create/exists/blocked` 与 `plan_hash`；可选查询参数 `keys`（逗号分隔）仅预览指定子目录 | 零写；未知目录键返回 422；同名文件、链接或越出根目录为 `blocked` |
| `POST /api/v1/companies/{company_id}/subdirs/create` | `create_subdirs` | `confirm=true` + 预览的 `plan_hash`（与可选 `keys`）后只新建空目录，返回 `created/skipped/failed` | 422 `COMPANY_CONFIRM_REQUIRED`；清单 revision 或任一路径状态变化返回 409 `COMPANY_PLAN_STALE`，须重新预览 |
| `GET /api/v1/companies/{company_id}/directories` | `state.company_views.company_directories` | 六个子目录各自的 `target_id`、`active/read_only`、上次投影（`projection.summary_exists/summary_updated_at/cost_detail_exists/cost_detail_updated_at`）与 `freshness`（`monitored/fresh/stale/never_built/unknown/missing_dir/not_checked`，带 `added/updated/deleted/source_file_count/complete/message`） | `check_freshness=false` 跳过比对；比对只读、有界（20,000 项或 2 秒），不建目录、不修复状态文件、不触发汇总 |
| `POST /api/v1/companies/{company_id}/refresh-data` | `state.company_views.refresh.start` | 启动（或复用运行中的）该公司非监控发票目录后台只读增量读取；可选 `keys`（限三类发票目录）与 `force`，仅把完整代际发布到本机 workspace（`source_exported=false`），不切 `watch_dir`、不向源目录写文件；完成后写 `company.data_refreshed` SSE 事件 | 需同源写校验；非法 `keys` 返回 422；服务关闭中返回 503；活动监控目录自动跳过 |
| `GET /api/v1/companies/{company_id}/refresh-data` | `state.company_views.refresh.status` | 返回该公司最近一次只读读取任务的 `status`（`idle/running/completed/failed`）、进度文案与逐目录结果 | 只读查询，不触发扫描 |
| `GET /api/v1/companies/{company_id}/ledger` | `state.company_views.company_ledger` | 进项（成本发票目录）与销项（开具发票目录）按 `granularity=month/quarter/year` 汇总，可选 `start/end`（YYYY-MM）；返回 `periods[]`（各期 `input/output` 的张数、不含税、税额、价税合计，票面差额，`taxpayer_types`）、`totals`、`undated`、`excluded[]`（原因 `amount_unrecognized/amount_conflict/amount_inconsistent`）、`merged_copies`、`out_of_range`、`parties`、`warnings[]`、`checks[]` 与 `checks_ok`、`sources`（两目录的投影与 `freshness`），以及 `basis=invoice_face`；`bank`（`include_bank=false` 时为 `null`）：银行流水目录的 `state=ok/no_statements/missing_dir/unreadable`、`message`、`file_count`、`cached`，`ok/no_statements` 时另有 `accounts[]`（尾号、户名、开户行、对账单覆盖月份、各期与合计的 `opening/inflow/outflow/closing/rows/missing_months/ok`）、`periods[]`（各账户合并，任一账户缺月则余额为 `null`、`complete=false`）、`totals`、`sources`（对账单/回单/未识别）、`issues[]`（对账单自检）、`checks[]` 与 `checks_ok` | 只读上次投影（含手改字段），不触发汇总；银行流水在请求时只读解析对账单 PDF（不解析回单，不写公司资料夹），按文件签名缓存在内存；422 `COMPANY_LEDGER_INVALID` 或参数校验失败；票面口径，不是利润或应纳税额；`bank.checks_ok` 不并入发票的 `checks_ok` |
| `GET /api/v1/companies/{company_id}/compare?a=&b=` | `state.company_views.compare` | 抵扣核对与属期文件夹检查共用实际单元格读取结果，工作表声明范围不用于判空。按两类子目录的关系选算法（WS-07 第 4 步），`a`、`b` 顺序无关，可选 `start/end`（YYYY-MM）。三种关系都另返回 `records.{a,b}`（并排原始记录：`id`、号码、日期、对方、金额、文件，`a` 为发票目录，`b` 为开具发票 / 对账单行 / 清单行），各类目（进销存品类与规格、往来单位与逐笔对应、抵扣所属期与对上的清单行）带 `record_ids.{a,b}`，进销存逐月行、往来单位与抵扣所属期另带后端生成的计算过程 `steps[]`（WS-04）。`cost_invoice_dir` / `issued_invoice_dir` ⇄ `bank_flow_dir`（`relation=settlement`，`side=payable/receivable`，往来核对）：`state=ok/no_statements/missing_dir/unreadable`、`parties[]`（期初、本期发票、本期收付、期末、`unpaid[]`、`unallocated[]`）、`matches[]`（`kind=one_to_one/combination`、依据、流水与发票）、`red_offsets[]`、`red_unmatched[]`、`ambiguous_flows[]`、`non_invoice_flows[]`（`reason=no_party/no_name/own_account`）、`excluded_invoices[]`、`totals`、`warnings[]`、`checks[]` 与 `checks_ok`；`cost_invoice_dir` ⇄ `issued_invoice_dir`（`relation=inventory`，进销存）：`state=ok/no_details/missing_dir`、`first_month`、`cost_label`、`opening`（`source=ledger/zero`、`month`、`read_months[]`、`files[]`、`items[]`、`unassigned[]`、`error`、`ledger` 所用科目表相对路径）、`items[]`（品类、单位、`account_code`，期初/购入/销售/成本/期末，`oversold`、`sold_never_bought`、`months[]` 逐月含加权单价与说明、`specs[]` 规格细分只含购入数量/金额、销售数量与 `net_qty`）、`oversold[]`、`excluded[]`（燃油、无库存明细的电梯等做账不记库存商品的行也在此，`reason` 写明）、`totals`（含 `open_amount`）、`warnings[]`、`checks[]` 与 `checks_ok`；`cost_invoice_dir` ⇄ `input_deduction_dir`（`relation=deduction`，抵扣核对）：`state=ok/no_lists/missing_dir/unreadable`、`periods[]`（清单行数、当期开票、前期开票、其它、目录无原票、未勾选、有效抵扣税额）、`lists[]`、`matched[]`（`timing=current/carried/after_period/unknown`、清单税额与发票税额、`tax_ok`）、`list_only[]`、`not_selected[]`、`duplicates[]`、`not_listed`（`special[]` 带 `later_list_periods`、`ordinary` 计数、`unknown_type[]`）、`unrecognized[]`、`empty_lists`、`warnings[]`、`checks[]` 与 `checks_ok`、`sources` | 只读：成本发票读上次投影（进销存经 `CostProjectionService.read_only_inputs`，不刷新、不重写工作簿），清单在请求时只读解析并按文件签名缓存；没有勾稽关系的组合 422 `COMPANY_COMPARE_UNSUPPORTED`，月份不合法 422 `COMPANY_COMPARE_INVALID`；已勾选不等于已申报 |
| `GET /api/v1/companies/{company_id}/same-number?a=&b=&b_company=` | `state.company_views.same_number` | 同号检查（WS-04）：两个没有勾稽关系的发票目录（成本发票 / 开具发票 / 费用报销），`b_company` 省略即同一公司；按发票号码列出两边都有的发票 `matches[]`（`kind=duplicate` 疑似重复 / `pair` 两家公司一方开具一方取得的同一张票，`amount_differs`、`party_differs`、两边摘要、`record_ids`、`steps`），`counts`、`records.a/b`（每张发票一条，同票多格式合并，无号码单列）、`checks[]`（有号码 + 无号码 = 原始记录合并后张数）、`warnings[]`（无号码、金额未识别、投影过期、两家纳税人身份不同）与 `sides`；比较（`compare`）与同号检查的 `records` 中，属于监控目录且列表非临时结果的发票记录另带 `preview: {target_id, items: [{invoice_key, source_path}]}`（同票各格式，最多 100 条），供页面原样提交 `preview-jobs`，其它目录的记录不带 | 只读上次投影，不写文件；非发票目录或同一目录 422 `COMPANY_COMPARE_INVALID`；同一公司有勾稽关系的组合 422 `COMPANY_COMPARE_UNSUPPORTED`（用 compare）；目录缺失 `state=missing_dir`；不按金额、日期或户名关联 |
| `GET /api/v1/companies/{company_id}/projects` | `state.company_views.company_projects` | 公司项目汇总（WS-03）：可选 `granularity/start/end`；`projects[]`（项目名，`unassigned=true` 为未归属；进项/销项张数与金额、票面差额、`periods[]`）、`project_names`、`aliases`（重命名映射）、全量 `invoices[]`、`unassigned_invoices[]` 与 `manual_invoices[]`（`source=remark/manual/conflict/none`、备注识别到的名称、`assignable`）、`assignments_revision`、`warnings[]`、`checks[]`（与发票账簿合计一致）与 `checks_ok` | 只读；`项目归属.json` 损坏或 `aliases` 存在自映射/环时 409 `COMPANY_PROJECTS_UNREADABLE`；资料夹不可用 409 `COMPANY_ROOT_UNAVAILABLE`；票面口径，不是项目利润 |
| `PUT /api/v1/companies/{company_id}/projects/assignments` | `save_project_assignments` | 请求 `{revision, assignments?: {发票号码: 项目名}, unassigned?: [发票号码]}`；非空名写入人工值，空字符串清除人工值恢复备注，`unassigned` 显式移出至未归属（覆盖备注）；写入公司资料夹根目录 `项目归属.json`，返回新 `assignments_revision` | 同源写；版本不符 409 `COMPANY_PROJECTS_CONFLICT`；同号冲突/号码非 8—20 位数字/项目名 >60 字 422 `COMPANY_PROJECTS_INVALID`；损坏文件拒绝覆盖 |
| `POST /api/v1/companies/{company_id}/projects/rename/preview` | `preview_project_rename` | 请求 `{revision, from_name, to_name, sync_service_costs?}`；零写入计算全公司受影响人工/备注发票数、是否合并至已有项目、关联 `服务成本归集.json` 条数与版本，返回 `preview_hash` | 同源；原项目不存在/同名/超长 422；`revision` 不符或关联文件损坏 409 |
| `POST /api/v1/companies/{company_id}/projects/rename` | `rename_project` | 请求 `{revision, from_name, to_name, preview_hash, confirm: true, sync_service_costs?, service_costs_revision?}`；在 `PRICING_LOCK -> _projects._lock` 锁序下重验 `preview_hash`，重写人工归属并单跳折叠 `aliases`，按勾选同步更新 `服务成本归集.json` | 同源写；不修改源发票；缺确认 422；预览过期/版本变化 409 `COMPANY_PROJECTS_CONFLICT` |
| `GET /api/v1/invoice-tags`、`PUT /api/v1/invoice-tags` | `state.company_views.invoice_tags` / `save_invoice_tags` | 发票标签定义（WS-06）：`{revision, tags: [{id, name, color, meaning}]}`；PUT 以 `{revision, tags}` 整体替换（无 `id` 为新建），返回 `purged_companies` 与 `purge_failed`（删除标签时从各公司资料夹移除标记） | 存 `runtime/local_state/invoice_tags.json`；同源写；名称 1—12 字不重复、颜色 `#RRGGBB`、意义 ≤120 字、最多 30 个，否则 422 `INVOICE_TAGS_INVALID`；版本不符 409 `INVOICE_TAGS_CONFLICT`；损坏 409 `INVOICE_TAGS_UNREADABLE` |
| `GET/PUT /api/v1/companies/{company_id}/invoice-tags` | `company_invoice_tags` / `save_company_invoice_tags` | 公司发票的标记：`{revision, invoices: {发票号码: [标签 id]}}`；PUT `{revision, changes: {发票号码: [标签 id]}}`，空列表清除 | 存公司资料夹根目录 `发票标签.json`；同源写；未知标签 422；版本不符 409；损坏文件拒绝覆盖。标签只用于显示，不改金额、状态、勾选合计或投影字段 |
| `GET/PUT /api/v1/companies/{company_id}/payroll` | `payroll` / `save_payroll` | 工资社保（WS-05 第三阶段）：GET（可选 `reveal=true`）返回 `folder/folder_present`、`files[]`（`kind=excel/pdf/image/other`，`status=parsed/skipped/error`，图片提示不识别）、`months[]`（`month/source/rows[{insurance, total, unit, personal, checks[]}]/unit_total/personal_total/total/checks_ok`）、`confirmed`（已写入的社保明细）、`tax_file/tax_revision`、`people[]`（默认脱敏）与 `people_masked`；PUT `{revision, months: {YYYY-MM: {rows, source} \| null}}` 写 `申报数据.json` 的 `社保明细`（null 删除该月） | GET 只读；PUT 同源写；没有 申报数据.json 409 `PAYROLL_TAX_MISSING`；文件损坏 409 `PAYROLL_TAX_UNREADABLE`（不覆盖）；revision 不符 409 `PAYROLL_CONFLICT`；月份或行格式不对 422 `PAYROLL_INVALID`；保留文件其他键 |
| `GET /api/v1/companies/{company_id}/period-folders?key=`；`POST /api/v1/companies/{company_id}/period-folders/moves`、`POST /api/v1/companies/{company_id}/period-folders/moves/{job_id}/confirm`、`GET /api/v1/companies/{company_id}/period-folders/moves/{job_id}` | `period_folders` / `prepare_source_move` / `confirm_source_move` / `source_move` | 属期文件夹核对与移动（WS-05 第二阶段）：GET 按内容期间对照所在属期文件夹，返回 `folders[]`、`items[]`（`file` 子目录内相对路径、`folder/folder_period/content_period`、`status=ok/mismatch/outside/unknown`、建议 `target` 与 `target_exists`）与 `mismatched`；POST moves `{key, items: [{file, target}]}` 只生成计划（`job_id/state/files[{file, target, new_folder, status}]`），confirm `{confirmed: true}` 逐文件执行，GET 读执行日志 | `key` 只能是 `input_deduction_dir` / `bank_flow_dir`，否则 422 `SOURCE_MOVE_INVALID`；子目录缺失 409；同源写；目标已有同名、越出子目录、链接、新文件夹不是 `YYYY-MM`、与监控目录重叠 422；计划 5 分钟过期 409 `SOURCE_MOVE_EXPIRED`；文件或目标变化 409 `SOURCE_MOVE_STALE` 且一个都不移动；重放确认只返回已记录结果；不返回绝对路径 |
| `GET/POST /api/v1/companies/{company_id}/voucher-drafts` | `state.company_views.voucher_drafts` / `generate_voucher_draft` | GET：列出公司资料夹 `做账草稿/` 下的 `凭证草稿_*.xlsx`（`name/size/modified_ns`），并带 `formats[]`（`key/label/status=verified\|experimental\|custom/note/file_suffix`，自定义模板另有 `usable/mapping/unmatched/missing`）与 `template_folder`，以及 `inputs`（`做账草稿/账套读回/` 下可选的 `booked` 序时账与 `ledgers` 科目表快照、`tax_file` 是否已有 申报数据.json、`current_month`）。POST（WS-05 第二阶段）`{from, to, month_end?, booked?, ledger?, confirm: true}`：与 `voucher_cli draft` 同一入口生成 `凭证草稿_<起>_<止>.xlsx`，已有同期表先备份到 `做账草稿/历史/` 并沿用审核；返回 `name/tax_file_created/vouchers/low_confidence/missing_accounts/backup/carried{kept, review_again, new, gone, summaries_kept}` | GET 只读；POST 同源写，未确认、月份格式 / 起晚于止 / 未来月份、读回文件不在列出范围 422 `VOUCHER_DRAFT_INVALID`；缺对账单 / 科目表 / 发票明细等生成失败 422 `VOUCHER_DRAFT_GENERATE_FAILED`；现有表无法读取 422 `VOUCHER_DRAFT_UNREADABLE`（不覆盖）；不写 `凭证/`、不连接账套 |
| `GET/PUT /api/v1/companies/{company_id}/voucher-drafts/{name}` | `voucher_draft` / `save_voucher_draft` | GET 读“凭证审核”表，按凭证返回 `month/number/date/approval/debit_total/credit_total/errors/warnings/lines[]`（`row` 为表内行号；摘要、科目编码、科目名称、借贷、供应商、数量、待处理、置信度、依据），并带 `revision`（文件 SHA-256）、`books_error`、`books_source`、`approved`、`blocked`；校验复用导出的 `jierui.validate`，只读该草稿生成时用的科目表（`草稿生成参数.json` 记的 `做账草稿/账套读回/科目表_*.json` 快照或 `凭证/科目表.json`；命令行生成的表按最新快照，`books_source` 为其相对路径；记录的快照不在时全部不可审核）与 `辅助核算档案.json`；保存与导出用同一份。GET 另返回每张凭证的 `source_documents[]`（发票：种类、号码、开票日期、记入期、`cross` 跨期、`override` 人工调整、`movable`；银行流水：不可调整）、`periods_revision/periods_error/cross_period_hint`、草稿的只读核对表 `sheets[]`（`name/columns/rows/truncated`，每表最多 2000 行）与 `current_month`。PUT `{revision, vouchers: [{month, number, approval?, move_month?, date?, lines?: [{row, summary?, code?, debit?, credit?, supplier?}]}]}` 只改已有行的这几列（改编码时同步科目名称）、审核列，以及所属期 / 记账日期（移月时重编号），返回重读结果与 `saved_rows/saved_approvals/moved[]`（`from/to` 的月份与凭证号）；所属期为未来月份或格式不对 422 `VOUCHER_DRAFT_INVALID` | 同源写；只接受 `做账草稿/` 内非链接的 `凭证草稿_*.xlsx`，否则 422 `VOUCHER_DRAFT_INVALID` / 404 `VOUCHER_DRAFT_NOT_FOUND`；表不可读 422 `VOUCHER_DRAFT_UNREADABLE`；版本不符 409 `VOUCHER_DRAFT_CONFLICT`；要审核通过的凭证校验不过时 422 `VOUCHER_DRAFT_NOT_APPROVABLE`（`error.details[]` 逐张列原因），整批不写；改过且本次未重新审核的已通过凭证清空审核；不写 `凭证/`、不连接账套，导出仍由 `voucher_cli export` 读同一工作簿 |
| `POST /api/v1/companies/{company_id}/voucher-drafts/{name}/rebook` | `rebook_voucher_invoice` | 改记入期（WS-05 第二阶段）：`{revision, number, month, reason}`，`month` 为空或等于开票月即撤销调整；写 `做账草稿/记入期调整.json` 后按该表上次生成参数重新生成（沿用审核）；返回 `periods_revision`、`generation_remembered`、`out_of_range`、`generated`（同生成结果） | 同源写；发票不在 成本发票明细.csv、月份格式错或晚于本月 422 `VOUCHER_DRAFT_INVALID`；revision 不符 409 `VOUCHER_PERIODS_CONFLICT`；调整文件损坏 409 `VOUCHER_PERIODS_UNREADABLE`；不移动任何源文件 |
| `POST /api/v1/companies/{company_id}/voucher-drafts/{name}/export` | `export_voucher_draft` | 页面导出（WS-05 第二阶段 / BK-01）：请求 `{revision, preparer, after?: {YYYY-MM: 账套已用到的号}, format?: jierui\|ningmeng\|yonyou_t3\|template:<文件名>, confirm: true}`，调用 `jierui.export`（format 决定写出格式，默认捷锐）（与 `voucher_cli export` 同一输入：科目表、辅助核算档案、`凭证/导入/模板原件.xlsx`，输出 `做账草稿/捷锐导入_<月>_<时间>.xlsx`、`已导出凭证.json`，仅未绑定来源的旧表继续更新 `做账习惯.json`）；返回 `files[]`（只含文件名）、`exported/skipped`、`errors[]`、`blocked_months[]`、`warnings[]`、`duplicates[]`、`learned` | 同源写；未确认、缺制单人（1—20 字）、`after` 不是 0—999 整数、未知格式或模板缺必需列 422 `VOUCHER_DRAFT_INVALID`；缺科目表 409 `VOUCHER_DRAFT_BOOKS_UNAVAILABLE`；revision 不符（在导出锁内复核）409 `VOUCHER_DRAFT_CONFLICT`；只导出“通过”的凭证，某月有不合格凭证整月不写，已导出过的跳过；不写 `凭证/`、不连接账套 |
| `GET /api/v1/companies/{company_id}/directories/{key}/invoices` | `directory_invoices` | 与 `GET /api/v1/invoices` 相同的筛选与分页参数和行结构（目录页的开票时间表头消费已有 `date_sort=asc/desc`，全选沿用同一参数，排序在分页之前），另有可选 `tag`（按标签筛选，先筛后分页）；每行附 `tags`（标签 id），返回 `tags_error`（标记文件读不出时说明原因，列表照常）；非活动目录读上次汇总，`read_only=true`、行内 `detail_url=""`；活动目录交给 `state.invoices`，`read_only=false` | 未知子目录 404 `COMPANY_DIRECTORY_NOT_FOUND`；只读行不能用于预览、打印、改名、删除（这些接口仍校验活动 `target_id`） |

失败统一为 `{ok:false, detail, error:{code, message, field?}}`：422 `COMPANY_INVALID`（`field` 指向 `name/root_dir/subdirs.<key>/taxpayer_periods[...]/revision`）、409 `COMPANY_REVISION_CONFLICT`。

纳税人类型以公司清单为准（2026-11-10 用户决定）：活动 `watch_dir` 所在公司在当月有登记时，`GET /api/v1/cost-analysis*` 的 `reference_tax_profile.taxpayer_type` 取自清单，新增字段 `taxpayer_source`（`company_registry/cost_settings/default`）与 `company_name`；`POST /api/v1/cost-analysis/reference-status` 提交不同的 `tax_profile.taxpayer_type` 返回 400，销项税率仍可保存。清单增删改使活动公司当月类型变化时，写接口响应带 `cost_workbook: {refreshed, reason}`（`sync_running` 表示正在同步、由该次同步写入，`no_cost_detail` 表示尚无成本明细）。

### 3.6 皮肤

[WS-15](../PRODUCT_BACKLOG.md#ws-15) 复用首屏 `#activeSkinStylesheet` 与设置页预加载。Ink Pulse 1.5.0 和 Animal Island 2.2.0 的版本由清单与服务同步，CSS 的 `?v=` 仍由文件修改时间与大小生成。工作区背景和欢迎卡随样式表切换，恢复模式不加载皮肤。

| 方法与路径 | AppState 入口 | 主要请求/返回 | HTTP 语义 |
|---|---|---|---|
| `GET /api/v1/skins` | `skins` | 内置/导入皮肤、活动皮肤和运行态路径 | 设置页、皮肤页、服务端首屏注入 |
| `POST /api/v1/skins/import` | `import_skin` | 原始 ZIP body | 类型错误 `415`，体积超限 `413`，包校验错误按 `SkinServiceError` |
| `POST /api/v1/skins/replace` | `replace_skin` | 原始 ZIP body，按 manifest id 替换 | 不存在/冲突等由服务错误码表达 |
| `POST /api/v1/skins/{skin_id}/replace` | `replace_skin(...expected_skin_id)` | ZIP 的 id 必须与路径 id 一致 | 防止替换错对象 |
| `POST /api/v1/skins/{skin_id}/enable` | `enable_skin` | 启用指定皮肤 | 未找到返回服务层错误码 |
| `POST /api/v1/skins/reset` | `reset_skin` | 恢复无皮肤 | 默认可恢复入口 |
| `GET /api/v1/skins/{skin_id}/files/{file_path:path}` | `skin_file` | CSS/字体/图片内容，正确 media type | 路径必须停留在皮肤根内 |

### 3.7 Monitor bridge、OCR、事件、任务与关闭

| 方法与路径 | AppState 入口 | 当前语义 | 消费者/错误 |
|---|---|---|---|
| `GET /api/v1/bridge/status` | `bridge_status` | PID + lock 真值，返回 `running/ready/observer_active`、路径和最近状态 | 首页、设置页、backend |
| `POST /api/v1/bridge/health-check` | `bridge_health_check` | bridge 结构化诊断 | 首页 |
| `POST /api/v1/bridge/rebuild` | `bridge_rebuild` | 同步重建普通汇总和成本分析，之后读取开具发票目录做销项比对（`detail.cost_analysis.outbound`，不含逐品目明细），记录 task/event | 首页、成本、设置 |
| `POST /api/v1/bridge/start` | `bridge_start` | 启动独立 daemon，等待 `ready` | 首页、设置；启动不就绪返回 `ok=false` |
| `POST /api/v1/bridge/stop` | `bridge_stop` | 请求 daemon 停止，超时后可强制终止 | 首页、设置；不停止 WebUI |
| `POST /api/v1/bridge/open-log` | `open_monitor_log` | 打开业务监控日志 | 设置页 |
| `POST /api/v1/bridge/open-runtime-dir` | `open_runtime_dir` | 打开当前运行状态目录 | 设置页 |
| `GET /api/v1/ocr/settings` | `ocr_settings` | OCR 能力、脱敏后的配置（`provider_mode`/`endpoint_url`/`timeout_seconds`/`cloud_consent_acknowledged`/`enabled_companies`/`token_configured`/`ready`）与候选目录；永不回传明文 token | OCR/设置 |
| `PUT /api/v1/ocr/settings` | `update_ocr_settings` | 保存非秘密配置到 `runtime/ocr-settings.json`，token 单独写入 `runtime/.ocr-secrets.json`（`0o600`）并支持 `clear_token`；经同源写请求保护与 URL/凭据校验 | OCR/设置；非法参数 `400` |
| `GET /api/v1/ocr/service-status` | `ocr_service_status` | 返回当前 OCR 提供方模式（`disabled`/`paddle_api`/`paddle_self_hosted`）、`ready` 与运行态摘要 | OCR/设置 |
| `POST /api/v1/ocr/service-start` | `ocr_service_status` | 不拉起本地 OCR 进程，返回当前配置就绪状态 | 兼容占位 |
| `POST /api/v1/ocr/service-stop` | `ocr_service_status` | 不停止独立 OCR 进程，返回当前配置状态 | 兼容占位 |
| `POST /api/v1/ocr/open-log-dir` | `open_ocr_log_dir` | 打开候选诊断目录 | OCR 页 |
| `POST /api/v1/ocr/pick-file` | `pick_ocr_file` | 原生文件选择器 | OCR 页 |
| `POST /api/v1/ocr/pick-folder` | `pick_ocr_folder` | 原生目录选择器 | OCR/设置 |
| `POST /api/v1/ocr/list-files` | `list_ocr_files` | 枚举候选目录支持文件 | OCR 页 |
| `POST /api/v1/ocr/extract-text` | `ocr_extract_text` | 按当前配置调用 PaddleOCR 官方 API 或自建 HTTP 服务并命中 `runtime/ocr-cache.sqlite3` 内容哈希缓存，附带经规则校验的发票结构化字段；未启用返回 `ocr_disabled` | OCR 页；鉴权/限流/超时/网络错误返回脱敏 `error_code` |
| `POST /api/v1/ocr/local-smoke` | 路由常量响应 | 始终 `ok=false`，说明 core 未内置 OCR | 未启用能力 |
| `GET /api/v1/consistency-report` | `consistency_report` | `only_mismatch` 查询；同票多格式字段对照 | 一致性页 |
| `GET /api/v1/tasks/{task_id}` | `get_task` | SQLite task 状态与 detail | 不存在 `404` |
| `GET /api/v1/events/stream` | `event_stream` | SSE；`after` 优先于 `Last-Event-ID`，无游标从最新事件后监听；一旦结构化 shutdown 已被接受，生成器结束，不继续维持 WebView 的长连接 | `common.js`；15 秒空闲心跳注释；Uvicorn graceful shutdown |
| `POST /api/v1/server/shutdown` | `request_server_shutdown` | `{shutdown_behavior,remember}`；返回 `ok`、`scheduled/idempotent` 和确认后的行为，再延迟结束 WebUI | `remember` 非布尔或行为非法 `400`，关闭失败 `500`；macOS 原生停止固定 `keep_monitor + remember=false` |

health 的当前 API 契约是 `2026-08-02-release-update-v1`，做账协议是 `w9-ledger-review-v1`。构建清单与 health 都必须包含完整能力集合；除既有预览、打印、分类、合计、monitor 与关闭能力外，`release.package-identity.v1`、`settings.startup-surface.v1` 和 `updates.metadata-check.v1` 也是 macOS 严格握手必需能力。

## 4. HTTP 错误模型

| 状态码 | 触发场景 | 处理原则 |
|---|---|---|
| `400` | 非法 JSON/字段、过量选择、非法数量/加价率、单据规则错误、关闭选择错误 | 页面显示业务信息，不把它误报为断网 |
| `404` | 发票位置键、任务或单据候选不存在 | 刷新当前快照后让用户重选 |
| `409` | `invoice_key + source_path` 已过期、皮肤 id 冲突、公司清单 revision/补建预览过期或清单损坏等 | 不对新对象执行旧操作 |
| `422` | 公司清单字段校验失败（`COMPANY_INVALID`）或补建未确认 | 按 `error.field` 定位输入，不改写清单 |
| `413` | 皮肤 ZIP 请求体超过上限 | 在解压前拒绝 |
| `415` | 皮肤上传 media type 不是允许的 ZIP/二进制类型 | 不尝试猜测正文 |
| `500` | WebUI 关闭等无法安全完成的内部错误 | 保留 WebUI，允许用户查看状态并重试 |

部分旧式 AppState 操作使用 HTTP `200 + {ok:false,message}` 表达可诊断业务失败，例如目录不可用、打开文件失败和 monitor 未 ready。前端必须同时检查 HTTP 状态和 `payload.ok`。

<a id="sse"></a>

## 5. SSE 事件契约

事件保存在 SQLite `events`，每条包含 `seq/event_type/task_id/payload/error/ts`。客户端首次无游标连接从当前 `max_seq` 后开始，避免回放全部历史；显式 `after` 用于测试或受控回放；浏览器重连使用 `Last-Event-ID`。

| 事件族 | 当前事件 | 典型生产者/消费者 |
|---|---|---|
| 服务生命周期 | `server.started`、`server.background_ready`、`server.background_failed`、`server.background_stale`、`server.background_worker_retire_timeout`、`server.shutdown_requested`、`server.shutdown_failed`、`server.stopped` | AppState；`background_stale` 与 retire timeout 只作诊断，不触发当前目录的普通同步刷新 |
| monitor 生命周期 | `monitor.started`、`monitor.stopped`、`monitor.heartbeat`、`monitor.sync_completed`、`monitor.sync_failed` | daemon/synchronizer；`common.js` 监听状态与同步事件 |
| bridge | `bridge.started`、`bridge.stopped`、`bridge.start_failed`、`bridge.rebuild_completed`、`bridge.rebuild_failed` | MonitorBridge/AppState；页面在重建完成后刷新 |
| 发票与成本 | `invoice.changed`、`invoice.manual_fields_updated`、`invoice.files_renamed`、`manual_edit.synced`、`cost_analysis.updated`、`cost_analysis.reference_status_updated` | 首页、成本、单据按需刷新 |
| 配置和单据 | `settings.watch_dir_updated`、`settings.preferences_updated`、`settings.recent_watch_dir_removed`、`documents.*` | 设置页、单据页和事件诊断 |
| 皮肤与平台动作 | `skin.imported/replaced/enabled/reset`、`invoice.local_file_*`、`cost_analysis.summary_opened` | 主要用于诊断与审计，不都触发页面重载 |

`common.js.connectEvents()` 显式监听重建、目录切换、成本状态、monitor、发票变化和手改同步；它同时实现 `onerror` 可见断线状态与 `onopen` 重连刷新。页面可按原因过滤，不能假定所有事件都要重取所有接口。

<a id="sequence"></a>

## 6. 关键运行时序

### 6.1 正式启动与后台首轮同步

2026-09-07 启动诊断：根 `检查启动环境.bat` 转发正式启动器的 `-Diagnose`，在 Python、manifest 和启动 mutex 之前完成只读端口检查。真实启动失败先释放已持有的 mutex，再保存 `startup-diagnostic-<PID>.txt` 并显示原生前台提示；自动化可指定 `-NoDialog`，仍保留失败退出码。诊断与 backend 会重写的 preflight 分文件，包含 OS 监听 PID、可读进程名称/路径、配置位置和公开 health 白名单；查询超时/权限不足明确展示，不调用停止接口。

Desktop 的 `startup_diagnostics.rs` 直接读取 Windows IPv4/IPv6 监听表和进程信息，GUI 错误不再仅写 stderr；托盘和 `--diagnose-startup` 复用该诊断。无有效 bundle 时日志回退用户 diagnostics 目录；正常 runtime 的诊断按本次 PID 保存。服务自报请求固定 loopback、1 秒总期限、32 KiB 上限，只展示 PID/package_type/product_version/config_path/runtime_dir，不能触碰 Host RPC secret 或被当作授权。Windows 官方单实例插件使用由 EXE 和 runtime 路径派生的标识；同一环境唤回原启动方式，不同环境进入固定端口拒绝流程。产品元数据仍为 InvoiceHub。

直接 `python -m invoice_hub.api.main` 在导入模块级 app 之前预检查端口，失败以非零退出码打印监听 PID，不创建 AppState/投影/后台同步。该预检查不持有服务 socket，不代替 Uvicorn 的最终绑定，也不能保证并发两个首次启动之间没有竞争。

Tauri 的 setup 在事件循环中执行，不能只依赖 `Builder::build` 的错误返回。setup 内完成 owned child 清理后必须就地展示失败，再请求退出并保留失败退出码；不能让 `Err` 触发仅写隐藏 stderr 的 panic。Windows 自动化可显式使用 `--no-startup-dialog` 跳过弹窗，日志与退出码保留，普通双击默认仍展示。

宿主使用 Tauri `run_return` 取得实际退出结果后映射进程退出码，避免 Windows event loop 的普通 `run` 直接退出而丢失 setup 的失败标记。CLI 的诊断子进程使用现有 `child_environment()` 清除私有 host 变量，不能把尚未被 app 捕获的 Host RPC 凭据传给 netstat。

Windows venv 转发器的 CIM `ExecutablePath` 可以是基础 Python，而 `CommandLine` 首项仍为 `.venv` Python。`Test-IHProcessIdentity` 必须分别确认两者均属于 `Get-IHLaunchContext.IdentityPython`，再精确核验 `-m invoice_hub.api.main --root --config`；不能要求两个 Python 路径相同，也不能仅凭 health 绕过完整 CIM 的矛盾。该判断共用于启动复用和 PID 停止。release 仅提供随包 Python 候选，因此不接受源码 venv；不同配置的桌面实例占用端口时仍拒绝接管。

```mermaid
sequenceDiagram
    participant U as 用户
    participant BAT as 根 BAT / scripts/windows
    participant PS as run_start_localhost.ps1
    participant API as Uvicorn + create_app
    participant S as AppState
    participant Child as spawn 首轮同步子进程
    participant Lock as TargetProfile 写锁
    U->>BAT: 双击启动
    BAT->>BAT: 验证 Program Files PS7，再解析 PATH/App Alias PS7
    BAT->>PS: 可用 PowerShell 7 优先，强制或无 7.x 时用 5.1
    PS->>PS: 读配置、修复 runtime 文件槽位、探测首页
    PS->>API: 启动独立 Uvicorn 进程
    API->>S: create_state()
    S->>S: 初始化 SQLite/目录，写 server.started
    S-->>API: 应用可响应
    S->>Child: spawn profile/generation 快照
    PS->>API: 轮询 GET /
    API-->>PS: 200
    PS->>PS: 写 server.pid/server_state/log
    PS-->>U: 壳派发浏览器 URL
    Child->>Lock: 获取 profile 范围写锁
    Child->>Child: 比较签名，按需重建普通与成本投影
    Child-->>S: Pipe 返回结果（不直接发事件或通知）
    alt generation/profile 仍为当前活动档案
        S->>S: 更新缓存/状态并补发同步与 background ready/failed 事件
    else 目录已切换或任务已被替代
        S->>S: 仅记录 server.background_stale
    end
```

`/` 返回 200 不表示后台投影已完成；`health.background_status` 和事件用于区分 `initializing/running/ready/failed`。正式 BAT 不能只把 `%ProgramFiles%\PowerShell\7\pwsh.exe` 当成 PS7 真值：固定路径不可用时继续通过 `where.exe pwsh.exe` 解析 `PATH`/Microsoft Store App Execution Alias，并验证主版本为 7；`INVOICE_HUB_FORCE_PS51=1` 仍直接选择 5.1。当前启动脚本实现以首页 200 为就绪探测，随后 `Get-IHHealth` 必须从原始响应流按 UTF-8 解码再解析 JSON，因为 PS5.1 会在 `application/json` 无 charset 时错误解释 `.Content`；中文空格路径还原后仍执行完整 PID、配置、runtime、build/package 身份校验。长期启动真值约束仍要求同时关注端口、PID 和 stale state，修改启动链时必须按 [Windows 规则](rules/WINDOWS.md) 与 [监控规则](rules/MONITORING.md) 做相邻回归。

startup child、monitor daemon 与手动 `bridge/rebuild` 对同一 TargetProfile 都共用 `state_dir/.invoice_sync.lock` 的 profile 范围 OS 写锁，锁覆盖读取、决策、投影和 monitor 状态的完整写入段。子进程运行时显式关闭普通 sync SSE 与桌面通知；父进程只在 generation 和完整 profile 身份仍匹配时，才重建当前缓存、补发 `invoice.changed/cost_analysis.updated/monitor.sync_*` 与 `server.background_ready/failed`。身份不匹配时不改当前缓存或状态，只写含 captured/active target 的 `server.background_stale`。被替代的子进程和等待结果都有有界终止/等待；无法按时退出仅产生 `server.background_worker_retire_timeout` 诊断，不能把旧结果复活为当前目录状态。

`python -m invoice_hub.api.main` 会先经包级 `api.__init__`。该导出必须保持惰性，CLI 解析 root/config 并写入启动环境后才导入模块级 FastAPI app；否则 `app.py` 的默认实例与 CLI 再次调用工厂会各自产生 AppState 和后台 startup sync。

### 6.2 Monitor daemon 启动与 ready 握手

```mermaid
sequenceDiagram
    participant UI as 页面
    participant B as MonitorBridge
    participant D as daemon
    participant S as MonitorSynchronizer
    participant W as Watchdog
    UI->>B: POST bridge/start
    B->>B: 检查 PID + lock，清 stale lock/stop flag
    B->>D: Popen 独立 Python 进程
    D->>D: O_EXCL 获取 lock，写 ready=false
    D->>S: 第一次 startup_sync
    D->>W: 初始化 watch_dir + workspace observer
    alt Watchdog 可用
        W-->>D: observer_active=true
    else Watchdog 不可用
        D->>D: 保留 60 秒周期兜底
    end
    D->>S: 第二次 startup_sync 补漏
    D->>D: 写 ready=true 和 PID 对应状态
    B->>B: 最多等待 12 秒，校验 lock PID=status PID
    B-->>UI: 仅 running && ready 时 ok=true
```

两次同步夹住观察器初始化窗口。删除其中任一次都会重新引入“首次扫描结束、观察器尚未接管”的漏文件风险。

### 6.3 文件事件合并与周期补漏

```mermaid
flowchart TD
    E["Watchdog 文件事件"] --> K{"源发票或汇总 XLSX?"}
    K -->|否| Ignore["忽略"]
    K -->|是| Q["queue.Queue 入队"]
    Q --> D["取得首事件后等待 1 秒"]
    D --> M["去重 kind/path"]
    M --> S["event_sync 或 manual_edit"]
    P["每 60 秒"] --> S2["periodic_sync"]
    S --> C{"签名/缺失/schema/手改有变化?"}
    S2 --> C
    C -->|否| H["只写 heartbeat/check 时间"]
    C -->|是| R["重建普通汇总与成本投影"]
```

### 6.4 提取、同票纠偏与普通投影

```mermaid
flowchart TD
    Scan["递归扫描 PDF/OFD/XML"] --> Parse{"格式"}
    Parse -->|PDF| PDF["保留页边界的文本 + 坐标分类证据"]
    Parse -->|OFD| OFD["CustomTag/ObjectRef/TextObject 优先"]
    Parse -->|XML| XML["结构化字段/路径别名"]
    PDF --> Triple["同页锚点 + 货币候选<br/>唯一有序算术三元组"]
    Triple -->|"唯一且差额 <= 0.02"| Record["InvoiceRecord"]
    Triple -->|"无/多组/跨页/不一致"| Label["同行或紧邻货币标签 fallback"]
    Label --> Record
    OFD --> Record
    XML --> Record
    Record --> Family["按 20 位号码家族分组"]
    Family --> Party["XML > OFD > PDF 补空或纠正脏购销方"]
    Family --> Class["分类只补空；非空冲突保留"]
    Party --> Dup["按号码标重复"]
    Class --> Dup
    Dup --> CSV["workspace/发票汇总.csv"]
    Dup --> XLSX["workspace/发票汇总.xlsx"]
```

PDF 的 20 位号码、日期和两个主体序列不产出金额。PDF 优先使用页内唯一三元组；全票不征税且有等额合计与小写金额时可用严格的等额对，否则回退明确标签或留空。OFD 仍优先结构化字段；单页、同文档至多一个模板时允许坐标补空，保留原有结构化值，金额不一致时整组不补。既有 CSV/XLSX 列、Pydantic 字段和 HTTP 响应结构不变。成本坐标明细继续独立校验票头，不能反向覆盖；普通投影最后应用人工覆盖。单据逐文件缓存版本递增；已有普通与成本投影需重新汇总才会更新。

### 6.5 Excel 手改自动同步

```mermaid
sequenceDiagram
    participant D as daemon
    participant X as 发票汇总.xlsx
    participant C as 发票汇总.csv
    participant O as manual_overrides.json
    D->>X: 读取工作簿
    D->>C: 读取 CSV，以文件路径对齐
    D->>D: 只比较销售方/开票金额/发票号码
    alt 工作簿锁定或不可读
        D->>D: MANUAL_SYNC_GUARD_BLOCK
    else 无变化
        D-->>D: 返回 0，不重建
    else 有白名单变化
        D->>D: MANUAL_EDIT_DETECTED + GUARD_PASS
        D->>C: 原子重写 CSV
        D->>X: 重写一致的 XLSX
        D->>O: 持久化覆盖
        D->>D: MANUAL_EDIT_AUTO_SYNC
    end
```

重建完成后还会调用 `apply_manual_overrides_to_summary()`，因此自动提取不能覆盖已保存手改字段。

### 6.6 成本重建、状态恢复和开票参考

```mermaid
flowchart TD
    Files["同票 PDF/OFD/XML 候选"] --> Analyze["各格式结构化/坐标明细分析"]
    Analyze --> Score["除税校验 + 税额校验评分"]
    Score --> Best["选分数最高、可用且格式优先候选"]
    Best --> Detail["一条明细一行的成本 CSV"]
    Status["成本开票状态.json"] --> Merge["状态兼容合并"]
    WorkbookOld["既有工作簿开票参考 sheet"] --> Merge
    Detail --> Sheets["明细/销售方/项目规格/开票参考/校验"]
    Merge --> Sheets
    Sheets --> Workbook["成本发票汇总.xlsx"]
    Sheets --> API["CostAnalysisSnapshot"]
```

### 6.7 首页勾选合计

```mermaid
flowchart TD
    Req["invoice_key + source_path 列表"] --> Validate["用当前列表重新校验位置身份"]
    Validate -->|不一致| Stale["409 过期选择"]
    Validate --> Family["当前票号 -> 文件名20位号 -> 源路径"]
    Family --> Money["每家族、每金额字段收集合法 Decimal 集合"]
    Money -->|0 个值| Missing["缺失，不累计"]
    Money -->|1 个值| Add["累计一次"]
    Money -->|多个不同值| Conflict["冲突，不累计"]
    Family --> Cost["只读现有成本明细 CSV"]
    Cost --> Match["票号优先，源文件回退"]
    Match --> Group["项目+税率，再按规格+单位汇总"]
```

### 6.7.1 首页通用源文件镜像预览

```mermaid
flowchart TD
    Click["用户点击预览"] --> Request["POST preview-jobs\ninvoice_key + source_path"]
    Request --> Validate["逐条复核当前列表\nresolve 仍在 watch_dir"]
    Validate --> Signature["保留每条源文件和顺序\n记录 size + mtime_ns"]
    Signature --> Type{"受控格式"}
    Type -->|"PDF/安全 SVG"| MuPDF["MuPDF 按需 PNG"]
    Type -->|"OFD"| OFD["校验页面树/组件 → 独立 Java 21 OFDRW → PNG"]
    Type -->|"常见图片"| Pillow["Pillow 按帧 PNG"]
    Type -->|"XML"| Text["最多 2 MiB 安全纯文本"]
    Type -->|"其它"| Metadata["只返回元信息和打开入口"]
    MuPDF --> Modal["同一弹窗逐文件/逐页"]
    OFD --> Modal
    Pillow --> Modal
    Text --> Modal
    Metadata --> Modal
```

浏览器只得到不透明作业、文件序号、相对显示名和同源内容 URL，不得到绝对路径。每次内容/打开请求都会检查作业时限和文件签名；单文件失败不阻止用户切换其它文件。切换活动 `watch_dir` 会清空预览与打印缓存。

OFD 逐文件失败沿用 `preview_type=error/reason/error_code`，页面现有 `textContent` 错误展示与系统打开按钮消费，无新增路由或客户端路径参数。组件缺失/校验失败、忙碌、超时、字体缺失等使用 `ofd_*` 错误码；页请求失败为中文 HTTP 422，过期和源文件变化仍沿用 404/410 与 409。创建作业在既有 threadpool 中做有界 ZIP/页面树检查；PNG 请求启动最多一个 worker，25 秒超时回收，管道返回四个大端整数（IHO1/宽/高/字节数）及 PNG。后端复核 PNG 签名/IHDR、来源签名、作业存活和缓存上限后才交付。更多限制见 [OFD 预览说明](../OFD_PREVIEW.md)。

### 6.7.2 浏览器批量打印

```mermaid
flowchart TD
    Click["用户点击打印"] --> Popup["同步打开 about:blank"]
    Popup --> Request["POST print-jobs\ninvoice_key + source_path"]
    Request --> Validate["复核位置身份 + 同票家族"]
    Validate --> Choose["选当前目录 PDF\nOFD/XML 可回退同票 PDF"]
    Choose -->|任何家族无 PDF| Fail["422 整批失败，不漏打"]
    Choose --> Render["工作线程 150 DPI 渲染\n页数/像素/字节/缓存上限"]
    Render --> Job["15 分钟内存作业"]
    Job --> Page["新窗口加载每页 PNG"]
    Page --> Native["window.print()"]
```

每个原 PDF 页面独占一张打印机当前纸型的横向或纵向纸；多页发票不会为追求“一票一页”而丢页。打印页在首次调用前等待全部 PNG 解码和两次渲染帧，避免冷缓存下浏览器先捕获空票面；命名 `@page` 只声明方向，`.print-sheet` 使用页框 `100% × 100%` 而非固定 A4 或打印态 `100vw/100vh`，只在第二张及后续真实票面前 `break-before`，避免 A5/default margins 下的尾部空白页与预览持续重排。服务只记录作业创建、失败和打印页打开，浏览器不会可靠返回用户取消、打印机离线或实体出纸结果。首页必须在异步请求前同步打开空白窗口，否则浏览器会把完成后的新窗口视为非用户手势并拦截。

### 6.8 入库单/出库单预览与导出

```mermaid
sequenceDiagram
    participant UI as documents 页面
    participant S as AppState
    participant P as documents.py
    participant T as Excel 模板
    UI->>S: preview(invoice_number)
    alt 入库
        S->>P: 从成本明细 CSV 逐行构建
    else 出库
        S->>P: 扫 outbound_dir 同票文件并解析明细
    end
    P-->>UI: 行、金额、人民币大写、默认值
    UI->>S: export-status
    S->>S: 校验目标位于受控根、存在/占用状态
    UI->>S: export(mode=overwrite/copy)
    S->>P: 写模板
    P->>T: 超固定行数时移动合并区域并复制行样式
    P->>P: 临时 xlsx + os.replace
    P-->>UI: 导出文件与文件夹路径
```

### 6.9 皮肤 ZIP 导入和恢复

```mermaid
flowchart TD
    Upload["原始 ZIP，最多 10 MiB"] --> Entries["枚举非目录条目"]
    Entries --> Path["拒绝绝对路径/盘符/../重复/符号链接/加密"]
    Path --> Type["只允许 manifest/CSS/图片/字体/许可元数据"]
    Type --> Limits["文件数、单文件、解压总量限制"]
    Limits --> CSS["拒绝 @import、外链、data/javascript、缺失资源"]
    CSS --> Manifest["校验 id/name/version/entry"]
    Manifest --> Store["runtime/local_state/skins/imported"]
    Store --> Enable["skin_state.json 记录活动 id"]
    Enable --> Page["服务端首屏注入版本化 CSS"]
    Recover["?no_skin=1 或 reset"] --> Page
```

### 6.10 WebUI 关闭

顶部电源在所有普通页面始终打开确认弹窗，从 preferences 读取已保存行为作为单选默认值；设置内原按钮保留 ask/记住后直接执行的既有语义。二者共用控制器与 `{shutdown_behavior, remember}` API。弹窗同时锁定 html/body，取消恢复焦点，失败保留选择并允许重试；外部兼容服务保护同时作用于新入口。只有响应 `ok=true`、scheduled/idempotent 与行为一致后才标为已提交，并派发 `app:shutdown-accepted` 让 SSE 关闭并显示“关闭中”，避免主动关机被误报成断线。

```mermaid
sequenceDiagram
    participant UI as 设置页
    participant API as shutdown 路由
    participant S as AppState
    participant M as MonitorBridge
    participant P as Uvicorn 进程
    UI->>API: behavior + remember
    API->>S: request_server_shutdown
    alt stop_monitor
        S->>M: stop
        M-->>S: status
        S->>S: 必须复核 running=false
    else keep_monitor
        S->>S: 保留现有 monitor 状态
    end
    S->>S: 快照 server.pid 内容，写 state=stopping
    S-->>API: scheduled=true
    API-->>UI: 先返回成功响应
    API->>P: 约 0.8 秒后 finalize + SIGTERM
    P->>S: 写 state=stopped
    S->>S: 仅 PID 文件内容仍等于快照时删除
```

停止 monitor 失败时不能调度 WebUI 退出。PID 内容比较防止关闭旧实例时误删并发启动的新实例 PID。

新版构建前按[发版计划](../release/RELEASE_READINESS.md)核对版本。同步脚本读取版本源，预检派生 JSON、Cargo、独立验包器、平台脚本、工作流和第三方声明。关于页只展示实际读到的版本，尚未获取时不猜测版本号。离线关于页由 `about_documents.py` 直接提供新版摘要及隐私说明。打开说明本身不请求外站，起始页月历则由知识库联网设置与缓存决定是否查询。

### 6.11 Windows 自包含包构建

独立 core 升级时，`import_previous_settings.ps1` 将新旧根传给 `release.settings_migration`。先解析两个运行目录、检查配置和偏好，再按白名单合并。逐文件在目标同目录暂存、备份，依次替换配置和偏好。替换失败尝试撤回前一步，恢复受阻须查备份。相对目录由新配置所属根解释。Tauri EXE 走宿主用户状态路径，另见[回退演练](../release/RELEASE_READINESS.md)。

本流程适用于新的 Windows RC 构建。每个公开候选必须以其自身的包 SHA、依赖锁、source commit、core build ID 和环境建立证据；文档或治理设置不能替代这些证据，也不授权复用退休预公开包。

```mermaid
flowchart LR
    Config["机器配置 JSON"] --> Init["remote tip = HEAD = 独立 RC_SHA"]
    Init --> Commit["clean RC_SHA"]
    Config --> TestEnv["隔离 Python 3.14.6 + 两份锁 + 当前 RC .pth"]
    TestEnv --> Tests["release gate + full pytest/compileall/JS"]
    Tests --> Archive["Git archive 白名单快照"]
    Lock["Windows x64 哈希锁"] --> Runtime["只读 base-python + 离线 wheelhouse"]
    Runtime --> ProductRuntime["复制产品 runtime + 删除 Doc"]
    ProductRuntime --> Install["固定时间安装产品锁"]
    Install --> Normalize["删除 Scripts + 规范 RECORD"]
    Normalize --> RuntimeManifest["pip/import 检查 + runtime manifest + tree SHA"]
    Archive --> Assemble["确定性组装"]
    RuntimeManifest --> Assemble
    Assemble --> Meta["build/package manifest + SBOM + files SHA"]
    Meta --> Zip1["ZIP build A"]
    Meta --> Zip2["ZIP build B"]
    Zip1 --> Equal{"SHA-256 相同?"}
    Zip2 --> Equal
    Equal -->|是| Verify["静态 + 包内 Python 验包"]
    Equal -->|否| Stop["阻断发布"]
    Verify --> Offline["断网 wheelhouse 重装 + 再次双组装"]
    Offline --> Parity{"联网/离线 SHA 相同?"}
    Parity -->|是| Machine["正式 BAT/PS7/PS5.1/Tk/monitor 真机验收"]
    Parity -->|否| Stop
```

机器配置固定版本、Python、架构、包名、锁、staging、证据目录和两次/离线策略，但故意不保存会自引用的 `RC_SHA`；初始化器要求发布协调方单独交付的 40 位 SHA 与远端发布分支 tip、detached HEAD 相同。原生命令的输出必须先完整捕获并立即保存 `$LASTEXITCODE`，通过后才允许使用 `Select-Object -First 1` 等可能提前终止上游的处理；不得用预设退出码制造假通过，完整消费的 `Tee-Object` 实时日志不受此限制。源码测试环境独立安装产品锁和 test-tools 锁，只在自身 site-packages 用受边界校验的 `.pth` 绑定当前 RC `src`，确保 monitor/API 子进程仍导入同一源码；成品 runtime 不携带 pytest 或该绑定。产品 runtime 每次从保留官方 `Doc` 的只读 `base-python` 重建，只删除产品 `Doc`；哈希锁安装期间强制固定 `SOURCE_DATE_EPOCH` 并恢复调用者环境，随后删除内嵌 staging 路径的顶层 `Scripts`、结构化规范对应 RECORD，再执行 `pip check`、import smoke 和 runtime manifest。验包器必须反向拒绝任何大小写变体的 `python/Doc` 与 `python/Scripts`；`tests` 只允许出现在 `python/Lib/site-packages/**/tests/**`，项目源码、web、脚本、基础 runtime 和其它位置仍 fail closed。获准的依赖测试继续执行依赖范围的秘密与绝对路径扫描，并进入 runtime tree、逐文件 manifest、SBOM/依赖锁身份和 ZIP SHA；不得裁剪 wheel、改写其 RECORD、按包名硬编码例外或从哈希排除。Task 4 还必须保存 ZIP 成员与 wheel 锁 SHA 的来源闭环。构建收据追加机器配置 SHA 与 online/offline 模式。构建器不读取本机 `config/app.local.json`、未跟踪文件、真实业务数据或运行态。包内脱敏默认配置固定指向相对 `./发票文件` 与 `./运行状态`；Windows 运行时、依赖锁、package/build identity 和 SBOM 必须互相闭环。自动化、联网/离线同哈希和静态验包仍不能替代真实 Windows BAT、Tk、浏览器、monitor 与失败矩阵。

Windows 的精确 commit 源码快照必须在 `.gitattributes` 以 `text=auto` 固定自动识别的普通文本为 LF、保持二进制 `-text` 的前提下，以 `git -c core.autocrlf=false archive` 导出。发布契约必须先以 `core.autocrlf=true` 做全新 checkout 并要求无 tracked changes、二进制 blob/checkout 字节相同，再以 true/false 的实际 archive 复算 Core Build ID 并要求二进制字节与身份都一致；构建主机的 Git 配置不得改变发行身份或工作树清洁度。该隔离 checkout 契约必须同时兼容完整源仓库和 GitHub Actions 的浅源仓库；临时 fetch 应显式接受已知浅边界，不能通过要求 CI 拉取完整历史来掩盖测试夹具依赖。

### 6.12 macOS 壳启动、所有权与严格握手

```mermaid
sequenceDiagram
    participant U as macOS 用户
    participant A as SwiftUI 壳
    participant L as LocalBackendController
    participant P as Python/FastAPI
    participant W as WKWebView
    U->>A: 打开 InvoiceHub.app
    A->>L: 解析 Application Support 与固定端口
    L->>P: 探测 health
    alt 当前壳已有匹配的存活 Process/PID
        L->>L: 保持 ownership=owned
    else 兼容但归属未知
        L->>L: ownership=externalCompatible
    else 未运行
        L->>P: 用已校验 Python 和 Application Support config 启动
        L->>L: ownership=owned
    end
    L->>L: 比较 build/package/health/required 的发行身份、API、W9、能力、路径与 PID
    L->>P: GET 必需静态页面 + /openapi.json
    P-->>L: 页面成功 + 必需 API 路径已注册
    L-->>A: compatible 或详细拒绝原因
    A->>W: 只加载预期 127.0.0.1 主框架
    W->>W: bridge/open-panel 拒绝外部 origin 与子框架
    W->>W: 打印仅 exact about:blank -> 同端口 /invoices/print/{job_id}
```

`externalCompatible` 可以浏览共享页面，但不能通过 Swift 或设置页关闭后端，也不能从原生菜单、侧栏或壳内首页/设置页启动或停止 monitor、安装 Sparkle 更新或恢复更新 monitor；WKWebView 不提供 install bridge，handler 仍会二次拒绝。这是当前壳的所有权保护，不把无认证 localhost API 误描述为跨客户端权限边界。正式模式的 core 只从 `Contents/Resources/invoice-hub-core` 解析，资源无效时不允许用当前目录或 checkout 兜底。兼容握手不执行 `/api/v1/documents/state`、`/api/v1/bookkeeping/state` 等会读取真实业务目录的数据接口，所有探测都有时限。print path 只通过 `/openapi.json` 登记校验，探测不创建 job 或读取票面。owned 服务的一次 monitor/rebuild 失败只改变动作结果，不丢失所有权；每个异步结果还要重验发起时 generation、phase、health 和 Process/PID，过期结果不得复活 stopped 或覆盖新的 starting/stopping。更新 marker 的启动恢复仅在成功启动已转为 verified owned running 且 release startup gate 之后才可尝试；失败和 external 路径继续由启动收尾释放 gate。显式 shutdown 失败保留进程和 PID。App 真正退出时可终止 owned 子进程，但必须在确认进程已退出后才能 CAS 删除 PID 并清 ownership。

发行验证有且只有两种互斥模式。`--expect-internal-adhoc` 要求 staging App、实际解压的 Sparkle ZIP App、只读 DMG 内 App 与 DMG 容器全部为 ad-hoc，并拒绝 Developer ID Authority/Team ID；`--expect-notarized` 保持 Developer ID、Team ID、Hardened Runtime、公证与 staple 门禁。内部构建必须在调用验证器前对 DMG 容器执行 `codesign --force --sign -`，不能把无签名容器称作“内部未签名成功包”。固定 Mac Python runtime 在 manifest 前只裁剪三个 shell helper 与 pip/distlib 六个 Windows launcher，随后分别扫描全树的 Windows shell/binary；三份 App 的验包器仍独立拒绝全部平台污染，不能因上游来源而放行。

### 6.13 About、更新检查与安装

v1.2.0 客户端检查 `updates/stable/manual.json`，按平台选择 ZIP 或 DMG，由用户确认后在系统浏览器中手工下载。`latest.json` 同步提供 Windows 旧格式。旧版 v1.0.0 固定使用原域名，需直接访问发布页。下图中的安装分支仅适用于启用宿主安装的配置。详见[更新体系](../release/UPDATE_SYSTEM.md)。

```mermaid
sequenceDiagram
    participant UI as 设置/About
    participant API as AppState/UpdateService
    participant Feed as `v0.3` 固定 HTTPS Feed
    participant Platform as Windows 用户或 Tauri Host updater
    participant Monitor as 独立 monitor
    UI->>API: GET /api/v1/about
    API-->>UI: 本地版本、包、构建和缓存状态
    UI->>API: POST /api/v1/update/check {force}
    API->>Feed: 公共检查可 If-None-Match；Tauri approval 不带该头，3s connect/5s total，最多 256KB
    Feed-->>API: 公共检查可用 304 或 manual.json，安装授权要求最新 200 响应
    API->>API: 白名单、schema、版本、契约、受影响平台 package ID/core build 校验
    API-->>UI: up_to_date / available / offline / invalid / unsupported
    alt 手工下载
        UI->>Platform: 通过浏览器下载并校验 ZIP 或 DMG，用户备份后手工替换
    else 启用安装的 Tauri host
        API->>Platform: `update_check` 取得 host 验证候选（只回传版本）
        API->>API: 仅版本完全一致时授予内存 approval
        UI->>API: `POST /api/v1/update/install` `{}`
        API->>Platform: `update_install`（不转发版本、URL、路径或签名）
        Platform->>Platform: 原子消费 fresh candidate；spawn latch-blocked worker
        Platform-->>API: 写入并 flush `{"ok":true}`
        API-->>UI: accepted；不宣称安装完成
        Platform->>Platform: release latch；Tauri download + 内置签名验证
        Platform->>Monitor: authenticated pause；marker 后确认 stopped
        Platform->>Platform: install；Windows callback / macOS relaunch protocol
    end
```

`v0.3` 起，自动检查只在有效发行 package manifest 且 `auto_check_updates=true` 时延迟执行；失败不会阻塞 localhost、扫描或汇总，也不会覆盖上次有效 ETag/feed/result。Tauri host 只将随机 Host RPC token 传给其直接启动的 Python backend，backend 启动时捕获并从 descendant 环境清除；token 不得进入网页、Tauri command/event、API 响应或日志，携带 token 的 private loopback transport 必须显式禁用环境代理。更新命令面只有 `update_check/update_install`；网页不得获知 token、ownership secret、URL、签名或内部 artifact ID，也不能把原生能力变成任意 URL、路径或命令代理。`latest.json` 与平台更新元数据由同一工具从真实产物、收据、源码归档与固定 release Tag commit 的受控树生成，并通过版本、URL、长度、签名、source commit、tree SHA、文件数和 core build 一致性校验后才可上线。同一进程具备 Tauri host marker 与 private RPC 时，API、设置页和后台 timer 的 `check_for_updates` 调用都属于 strict delegated-install preflight；只有非 Tauri/非 host 检查不获取 `_host_update_lock` 并保留 `UpdateService.check` 的 cache/ETag/nonblocking-busy 语义。host 检查锁竞争时立即返回不持久化 busy 结果，不访问 metadata/candidate 且不清除既有 approval；install 锁竞争立即以脱敏 `HostRpcError` 失败，不消费 approval 或发送第二次 private RPC。host approval 必须在该 session 取得显式携带 `Cache-Control: no-cache`、不带 ETag 的 fresh allowed Feed `200` body并重新验证，缓存、`304`、离线和错误不授予 approval。Host updater metadata 与下载对象固定 5 秒时限；listener loop 主动清除到期 candidate。成功 HTTP install 只代表私有 commit 已被安全放行，不代表下载、安装或实体升级成功；Tauri 不向 Web 暴露用户取消、installer 或 restart 的最终结果。

L10-D 改变的是 host 内部 install 分支，不改变公开 body 或返回形状。双向 HMAC recovery、startup restore、
response-before-commit、CommitLost、coordinator restore 和平台退出都已接线；每个 marker/bridge 操作仍前后复核
同一 released lease，且仅 ready owned monitor 可暂停、later `running && ready` 才可清 marker。普通 localhost
bridge 并未因此获得跨客户端认证。ordinary development 与 internal-alpha 制品不会走该分支。

L10-E 只为 startup restore 建立一个 compile-bound development recovery-smoke：manifest 只能使用固定不可达的
`https://127.0.0.1:1/invoicehub-recovery-smoke/latest.json`、无验签能力 key sentinel 和精确三字段 updater 对象；
普通 stage/build 仍写 `enabled=false`。runner 在临时 HOME/state/runtime/watch 中预写
`auto_check_updates=false` 和同 scope marker，自身 HTTP allowlist 只有 `GET /api/v1/health`、
`GET /api/v1/bridge/status`、`POST /api/v1/bridge/stop`；authenticated `/bridge/start` 只能由 host recovery
内部调用。它不调用公开 update check/install，也不能验证签名或获得 candidate。macOS arm64 隔离样本已观察
owned monitor `running && ready`、marker 删除、显式 stop 和进程/端口/临时目录清理，runner 报告
`update_requests=0`；不得把该 profile 当作真实 Feed、更新成功或发行 smoke 证据。

hosted check 的 lock-contended 分支在 busy 结果后直接返回，不能落入统一的 `updates.checked` 事件写入；这使响应不依赖 SQLite，其他检查与成功路径仍记录事件。

`v0.3.0-alpha.2` public-preview 不新增业务 API、Feed 或 updater 契约。macOS public-preview
使用 `profile=release`，但 release profile 仅接受精确 `{"enabled": false}`，因此不会登记
endpoint、公钥或更新权限。receipt 的 pending 形式只允许组包器的首轮内部验证；公开验证默认只接受
包含精确 verifier ID、`ok/product_version/dmg_sha256` 输出且与实际 DMG 绑定的 finalized record。最终 DMG smoke 必须先独立复核 App/DMG/receipt，再挂载并复制 App，
为复制件写入 quarantine，以 `open -n -W -g` 经 LaunchServices 启动且只注入隔离 `HOME`；直接执行
`Contents/MacOS` 或传递 development state override 都不构成用户启动样本。smoke 只允许 health、
monitor start/status/stop 与固定 `stop_monitor` shutdown，后者会使 SSE 生成器结束，以免 EventSource
阻止 Uvicorn 退出。Windows workflow 只允许 GitHub-hosted runner 从精确 Tag 手动触发，只上传
Actions artifact；发布到 GitHub Release 仍须单独授权。

当前烟测在 LaunchServices 启动前复核固定端口与单实例套接字，通过 `-a` 指定临时复制件。等待期间若 `open -W` 已退出，报告状态码与隔离 runtime 下的启动探针存在性并终止本次样本。

## 7. 接口变更检查表

修改任一接口、事件、页面状态或产物字段时，按以下链路检查：

1. `api/app.py` 的方法、路径、错误码和响应时序。
2. `AppState` 或对应服务的业务返回。
3. 使用该字段的模板、页面 JS、可见文案和空/失败/处理中状态。
4. SSE 生产者、`common.js` 监听和页面按原因刷新策略。
5. CSV/XLSX/JSON/SQLite 的字段与真值位置。
6. `tests/test_api_contract.py`、相关业务测试和 `tests/test_frontend_contract.py`。
7. 静态文件变更时全部模板的 `?v=` 以及真实 localhost 资源送达。
8. 同步更新本页、[数据结构与算法](DATA_AND_ALGORITHMS.md) 和 [Agent 任务导航](AGENT_TASK_MAP.md)。
9. 平台壳或构建握手变化时同步更新[平台架构](PLATFORM_ARCHITECTURE.md)和 macOS/Windows 工作流。
10. 更新 Feed 或安装流程变化时同步更新 `docs/release/UPDATE_SYSTEM.md`、双平台发布手册与元数据一致性测试。

## 8. 相关入口

- [开发架构总入口](../DEVELOPMENT_ARCHITECTURE.md)
- [平台架构](PLATFORM_ARCHITECTURE.md)
- [完整文件地图](FILE_MAP.md)
- [数据结构与算法](DATA_AND_ALGORITHMS.md)
- [Agent 任务导航](AGENT_TASK_MAP.md)
- [注释与设计原因地图](COMMENT_RATIONALE_MAP.md)

## 2026-11-16 设计提案与原型（非生产能力）

历史设计阶段的远程连接与增量流程见[WS-08/09 设计](../SERVER_CONNECTION_AND_CACHE_DESIGN.md) §5—9；当时尚未接入生产 API，当前只读试验版以本页顶部及设计 §0 为准。连接在线、同步状态与快照新鲜度分离；旧完整代际继续读，完成后原子切换，远程预览另建 source-bound 会话，不扩大现有本地接口。“打开服务器文件列表”只开右侧面板，目录名标签下拉选择子目录，面包屑返回祖先，统计取当前目录及子目录的缓存；空内容显示“无可读取的文件”，错误/无缓存不当空目录。移除独立服务器公司栏及全屏，两种面板宽度均限于主内容区，本机模块上下文保留。跨模块 SourceBinding 与完整 generation、首次清单/后续可靠 cursor/失效核对协议见设计 §11—12；标准 SMB/SFTP 不承诺断线重连免枚举。
