# InvoiceHub Agent 工程任务导航

[开工](#task-start) · [按问题查找](#quick-lookup) · [收尾与补漏](#task-closeout) · [跨线程接手](#task-handoff) · [开发架构](../DEVELOPMENT_ARCHITECTURE.md) · [文档导航](../README.md)

## 2026-12-30 全系统可视化导览、多标签独立滚动与走查增强（BK-02 / COST-10 / WS-20~23 / AGENT-05）

先读[设计标准](../design/WORKSPACE_UI_STANDARD.md)、[页面规则](rules/WEB_UI.md)、[做账规则](rules/BOOKKEEPING.md)与[成本规则](rules/COST_ANALYSIS.md)。后端从 `src/invoice_hub/services/company_payroll_template.py`、`src/invoice_hub/services/cost_ledgers.py`、`src/invoice_hub/services/company_ledger.py`、`src/invoice_hub/services/company_views.py` 与 `src/invoice_hub/api/routes/{company_workspace,companies}.py` 进入；前端从 `frontend/src/guides/{guideRegistry,guideContext,guide.css}`、`frontend/src/composables/useGuideTour.ts`、`frontend/src/components/guide/*`、`frontend/src/views/HomeView.vue`、`frontend/src/components/{CompanyPanel,CompanyDirectories,FolderGuide,LedgerGuide,CompanyPayroll,CompanySalary,CostLedgers,DirectoryInvoices,WorkspaceSettings,SettingsAgentPanel}.vue` 进入。最低回归：`vue-tsc --noEmit`、全量 Vitest（含 `guide-and-ux-wave.spec.ts`、`company-setup.spec.ts`、`companies.spec.ts`、`home-tasks.spec.ts`、`cost-workbench.spec.ts`、`settings.spec.ts`）、`vite build`、`tests/test_company_payroll_template.py`、`tests/test_cost_workbench.py`、`tests/test_company_{ledger,views}.py`、`tests/test_{workspace_frontend,frontend_contract,api_contract,development_documentation}.py`、`ruff check` 及隔离 Chrome E2E（`wave4_native_skins_e2e.mjs`、`month_review_e2e.mjs`、`wave0_ux_e2e.mjs`）。

## 2026-12-29/30 首页清空标签页、多布局日历与日程/截止待办（`home_tasks`）

先读[设计标准](../design/WORKSPACE_UI_STANDARD.md)、[页面规则](rules/WEB_UI.md)、[接口与流程](INTERFACES_AND_FLOWS.md)与[数据与算法](DATA_AND_ALGORITHMS.md)。后端独立库与接口从 `src/invoice_hub/services/home_tasks.py`、`src/invoice_hub/api/routes/home_tasks.py`、`src/invoice_hub/api/app.py` 进入；前端从 `frontend/src/homeTasksMarkdown.ts`、`frontend/src/homeLayout.ts`、`frontend/src/stores/homeTasks.ts`、`frontend/src/stores/workspace.ts`、`frontend/src/components/{HomeTaskBoard,HomeMarkdownText,TaxFilingCalendarCard}.vue`、`frontend/src/views/HomeView.vue`、`frontend/src/App.vue`、`frontend/src/prototype.css` 及 `web/static/skins/{ink-pulse,animal-island}/skin.css` 进入。最低回归：`vue-tsc --noEmit`、全量 Vitest（含 `home-tasks.spec.ts`、`app.spec.ts`、`tax-kb.spec.ts`、`toast-snackbar-tooltip.spec.ts`）、`vite build`、`tests/test_home_tasks.py`、`test_api_contract.py`、`test_workspace_frontend.py`、`test_frontend_contract.py`、`test_development_documentation.py`、`ruff check`，以及隔离 Chrome E2E（`wave4_native_skins_e2e.mjs`、`wave0_ux_e2e.mjs`）。

## 2026-12-29 工作区导航、银行工作台与独立月度核对（M0a–M3）

跨公司、跨期与核对结果的展示见[页面衔接](INTERFACES_AND_FLOWS.md#workspace-evidence)。同时核查 `WorkspaceConsistency.vue`、`company_views.py`、`EtaxDesk.vue`。回归补跑 `frontend/tests/{typography-and-overview,wave4-native-modules,etax-readonly,home-tasks}.spec.ts`、`tests/test_{company_views,company_bank,invoice_review_and_consistency,etax_readonly}.py` 与[浏览器专项](../BROWSER_E2E.md)。运行完整 pytest 时按 CI 将项目的 `src` 绝对路径传入 `PYTHONPATH`，使临时识别的独立子进程也能导入业务包。

先读[设计标准](../design/WORKSPACE_UI_STANDARD.md)与[页面规则](rules/WEB_UI.md)。导航与单宿主改动从 `modules.ts`、`router.ts`、`App.vue`、`WorkspaceSidebar.vue`、`CompanyBusinessHost.vue`、`stores/{companies,workspace}.ts` 进入；银行工作台改动从 `services/company_bank_{transactions,previews,layouts}.py`、`api/routes/companies.py`、`api/preview.ts`、`SourcePreview.vue` 与 `Bank*.vue` 进入；总览与月度核对从 `CompanyOverview.vue`、`composables/useMonthReview.ts`、`MonthReview*.vue` 与 `CompanyVouchers.vue` 进入。最低回归：`vue-tsc --noEmit`、全量 Vitest（含 `workspace-company-context`、`workspace-route-compat`、`business-host-singleton`、`bank-workspace`、`bank-preview`、`month-review`、`month-review-navigation`）、`vite build`、`tests/test_company_bank_{transactions,previews}.py`、`test_company_bank.py`、`test_company_receipts.py`、`test_workspace_frontend.py`、`test_frontend_contract.py`、`test_api_contract.py`、`test_tauri_lifecycle_contract.py`，以及隔离 Chrome E2E（`month_review_e2e.mjs`、`wave0_ux_e2e.mjs`、`n1_automation_agent_e2e.mjs`、`wave4_native_skins_e2e.mjs`）。

<a id="task-auto-03c"></a>

## 2026-12-22 完整票号与供应商明细核对

[AUTO-03C-6a](../PRODUCT_BACKLOG.md#auto-03c) 读[做账](rules/BOOKKEEPING.md)与[页面](rules/WEB_UI.md)。从 CompanyVouchers 的 appendNumber 到既有保存和读回，独立明细见 [核对脚本](INTERFACES_AND_FLOWS.md#voucher-import-check)。短测 test_voucher_import_check、test_voucher_pipeline 的读回路径、workspace-p3.spec.ts、类型、构建、voucher_pipeline_e2e.mjs。检查同税额、前导零、放弃修改及供应商匹配歧义。

## 2026-12-22 捷锐导出与序时账隔离核对

[AUTO-03C-6](../PRODUCT_BACKLOG.md#auto-03c) 读[做账](rules/BOOKKEEPING.md)。从 `company_vouchers.export_draft`、`jierui.export`、`review_record.snapshot` 到 [离线核对](INTERFACES_AND_FLOWS.md#voucher-import-check)，再看 `vouchers.load_booked` 和 `already_booked`。运行 `tests/test_voucher_import_check.py`、`test_voucher_pipeline.py`、`test_company_voucher_generate.py`、`test_company_vouchers.py`、`test_export_profiles.py` 和下方 10.2、10.3 的做账与银行回归。核对空账、接号、换序、辅助证据缺失、分录错位、部分或重复批次、整月读回及同税额保护。隔离演练不操作外部系统。

## 2026-12-22 月末结账前核查

[AUTO-03C-5](../PRODUCT_BACKLOG.md#auto-03c) 读[做账](rules/BOOKKEEPING.md)、[页面](rules/WEB_UI.md)、[成本](rules/COST_ANALYSIS.md)和[监控](rules/MONITORING.md)。从 `MonthClose.vue`、`MonthReview.vue`、`CompanyVouchers.vue` 到 `companies.py`、`company_month_close.py`、`company_voucher_sources.py` 和 `company_voucher_versions.py`。沿用下方凭证流水线及月度核对回归。加测 `test_voucher_pipeline.py -k month_close`、`test_company_month_review.py`、`test_source_bindings.py`、`month-review.spec.ts`、`workspace-p3.spec.ts`。核对无表、多表、空月份、资料缺口、失效分摊、跨表更正、换表冲突、过期响应及未保存保护。用 `voucher_pipeline_e2e.mjs` 与 `month_review_e2e.mjs` 从两处入口走查反查和重新核验。

## 2026-12-22 人工科目建议与分歧复核

[AUTO-03C-4](../PRODUCT_BACKLOG.md#auto-03c) 读[做账](rules/BOOKKEEPING.md)和[页面](rules/WEB_UI.md)。从 `company_voucher_review`、`company_voucher_habits`、`jierui.export` 到 `company_vouchers` 和 `CompanyVouchers.vue`。沿用下方凭证回归。加测仅人工修改且成功导出才记录、预览与重试、跨月更正、缺表及路径越界、同一往来多科目、科目停用、不同供应商、采购映射和还原。运行 `workspace-p3.spec.ts` 与 `voucher_pipeline_e2e.mjs` 核对宽窄屏填入、清空供应商提示和放弃改动。

## 2026-12-22 多账户、多税种与跨期冲销凭证

[AUTO-03C-3](../PRODUCT_BACKLOG.md#auto-03c) 读[做账](rules/BOOKKEEPING.md)和[页面](rules/WEB_UI.md)。由 `bank.checks`、`bank.matching`、`bank.classify` 到 `bank.voucher_checks`、`bank.vouchers`，由 `company_voucher_sources` 到 `jierui.export`。沿用下节回归范围。加测多户同额、内部转账、缺单、旧手续费、混合税费、跨期勾选、红蓝票全额和部分冲销、原始成本与导出前置关系。

## 2026-12-21 凭证审核体验与生成准确性

[AUTO-03C-1/2](../PRODUCT_BACKLOG.md#auto-03c) 读[做账](rules/BOOKKEEPING.md)和[页面](rules/WEB_UI.md)。从 `CompanyVouchers`、`company_vouchers`、`company_voucher_sources`、`bank.vouchers`、`bank.ledger`、`bank.classify`、`jierui.export_matches` 进入。最低回归凭证流水线、公司草稿生成与审核、月度核对、银行底稿和导出格式、工作区、API 与前端契约、前端类型、全量单元测试和构建。用 `voucher_pipeline_e2e.mjs`、`month_review_e2e.mjs` 和 `workspace_p3_e2e.mjs` 检查筛选、连续审核、来源与更正、分月预览和移动端交互。

## 2026-12-21 凭证备份空间与历史核查

[AUTO-03B-8](../PRODUCT_BACKLOG.md#auto-03b) 读[做账](rules/BOOKKEEPING.md)与[页面](rules/WEB_UI.md)。从 `CompanyVouchers`、`VoucherArchive`、公司路由到 `company_voucher_archive.inventory`。最低覆盖 `tests/test_voucher_pipeline.py`、`tests/test_source_bindings.py`、公司草稿、API、静态页面契约、工作区前端（含 `tests/test_workspace_frontend.py::test_workspace_internal_checks_are_not_business_labels`）、类型检查、构建与 `scripts/dev/voucher_pipeline_e2e.mjs`，检查公司切换、无表中断、部分统计、千批翻页、同名核查与恢复边界。调整其他页面文案还须回归对应确认请求及浏览器场景。

## 2026-12-21 配套文件备份与人工确认恢复

[AUTO-03B-7](../PRODUCT_BACKLOG.md#auto-03b) 读[做账](rules/BOOKKEEPING.md)和[页面](rules/WEB_UI.md)规则。由 `CompanyVouchers`、`VoucherRecovery` 经 `companies`、`company_views` 到 `company_vouchers.recover_metadata`、`company_voucher_publication.Recovery`。沿用下节凭证、工作区、月度核对回归，增加 `tests/test_company_views.py`、`tests/test_source_bindings.py`、`tests/test_voucher_pipeline.py` 的恢复、重连及写满场景、`frontend/tests/workspace-p3.spec.ts` 的首次中断和切换公司。运行 `scripts/dev/voucher_pipeline_e2e.mjs`，检查 1440/390 像素、旧记录、确认前无写入、确认后仅参数改变。

## 2026-12-21 凭证发布中断与重连核查

[AUTO-03B-6](../PRODUCT_BACKLOG.md#auto-03b) 读[做账](rules/BOOKKEEPING.md)和[页面](rules/WEB_UI.md)规则。审核表、生成参数和改期中断从 `company_voucher_publication`、`company_vouchers.generate_draft/check_publication`、`company_month_review.attach_vouchers` 和 `CompanyVouchers.vue` 进入。沿用下节回归范围，增加 `tests/test_company_month_review.py`、`test_reconnect_checks_whole_publication`、`test_generation_parameters_interrupted_and_invalid_marker`、首次生成中断与记录写满。无头 Chrome 检查版本不一致时历史备份可查、审批入口收起。Windows 句柄专项在临时公司测试保存、重生成、改期和参数文件占用，禁止以其他平台跳过为通过。

大表回归使用 `python -B scripts/dev/voucher_workbook_benchmark.py --invoices 1500 --events 6 --first-events 100`。实际网络盘须使用专门授权的隔离临时目录，逐项核对替换前后断连、重连与外部另存。故障注入与挂载盘实测分开记录。

## 2026-12-21 凭证连续翻页与写入中断核对

[AUTO-03B-5](../PRODUCT_BACKLOG.md#auto-03b) 先读[做账](rules/BOOKKEEPING.md)和[页面](rules/WEB_UI.md)规则。定位 `company_views.voucher_history`、`company_voucher_versions.HistoryCache`、`company_vouchers.draft_history/_published` 与 `CompanyVouchers.vue`。最低运行 `tests/test_voucher_pipeline.py`、公司草稿读写和生成、银行凭证、`frontend/tests/workspace-p3.spec.ts`、类型检查、构建、凭证流水线及月度核对浏览器走查。重点检查命中时换表、跨公司与备份隔离、同版本并发、占用、写满、回执丢失和只查不重放。

安装项目测试依赖后，使用 `python -B scripts/dev/voucher_workbook_benchmark.py --pages-only --invoices 200 --events 100` 测连续五页。可选 `--libreoffice`。Windows 单独运行 `python -m pytest tests/test_voucher_pipeline.py -k windows_open_handle`，在其他平台会跳过。真实网络盘需独立隔离目录，不在真实公司目录试断写。

## 2026-12-21 大型凭证工作簿稳定性

[AUTO-03B-4](../PRODUCT_BACKLOG.md#auto-03b) 先读[做账规则](rules/BOOKKEEPING.md)，定位 `jierui.read_review_xlsx/write_review_xlsx`、`review_record`、`company_vouchers`、`company_voucher_rows`、`company_voucher_versions` 与 `company_month_review`。最低回归凭证流水线、公司草稿生成和读写、月度核对、银行凭证与底稿、凭证浏览器走查和月度核对走查。重点核对写入末段冲突、记录缺段、异常备份、手改与撤销。

安装项目测试依赖后在 macOS 或 Linux 运行 `PYTHONPATH=src python -B scripts/dev/voucher_workbook_benchmark.py`。有 `soffice` 时加 `--libreoffice`，多凭证样本加 `--invoices 1500 --events 6 --escapes`。每个操作单独启动进程，耗时从接口调用前计，峰值为整个子进程最大常驻内存。用合成凭证逐项比对，耗时只作观察，不能用单次计时设硬门槛。Excel 与 WPS 桌面版需分别用隔离副本手动复测。

## 2026-12-21 复核记录分页与损坏审核表核查

[AUTO-03B-3](../PRODUCT_BACKLOG.md#auto-03b) 先读[做账](rules/BOOKKEEPING.md)与[页面](rules/WEB_UI.md)规则。`VoucherHistory`、`VoucherBackups` → 公司路由 → `draft_history`、`company_voucher_versions`、`read_review_xlsx`。最低回归 `tests/test_voucher_pipeline.py`（加 `-s -k many_long` 查看读取峰值与响应体积）、公司草稿、银行凭证、`frontend/tests/companies.spec.ts`、`frontend/tests/workspace-p3.spec.ts`、类型检查、构建与 `scripts/dev/voucher_pipeline_e2e.mjs`。检查文件冲突、备份只读、长历史翻页、窄屏借贷与 Esc 返回。

## 2026-12-21 跨表差异与单张凭证恢复

[AUTO-03B-1/2](../PRODUCT_BACKLOG.md#auto-03b) 读[做账](rules/BOOKKEEPING.md)与[页面](rules/WEB_UI.md)。从 `VoucherVersions`、`CompanyVouchers` 经公司路由到 `company_voucher_versions` 及审核表读写。最低运行 `tests/test_voucher_pipeline.py`、公司草稿与银行凭证测试、`frontend/tests/workspace-p3.spec.ts`、类型检查、构建与 `scripts/dev/voucher_pipeline_e2e.mjs`。检查跨期、过期、标记、备份失败、长历史和导出边界。

## 2026-12-20 凭证异常处理、复核历史与导出更正

[AUTO-03B](../PRODUCT_BACKLOG.md#auto-03b) 先读[做账规则](rules/BOOKKEEPING.md)和[页面规则](rules/WEB_UI.md)。从 `CompanyVouchers`、`VoucherReview` 到 `company_vouchers`、`company_voucher_review`、`review_record`、`jierui`。最低覆盖 `tests/test_voucher_pipeline.py`、公司凭证生成与读写、银行导出、`frontend/tests/workspace-p3.spec.ts` 和 `scripts/dev/voucher_pipeline_e2e.mjs`。跨月跳转与弹窗另回归 `month_review_e2e.mjs` 和 `workspace_p3_e2e.mjs`。

## 2026-12-20 自动化凭证与当期来源核对

[AUTO-03A](../PRODUCT_BACKLOG.md#auto-03-monthly-review) 先读[做账](rules/BOOKKEEPING.md)和[页面](rules/WEB_UI.md)规则。从 company_voucher_sources、company_vouchers、bank.vouchers、bank.jierui 和 CompanyVouchers 进入。最低覆盖 test_voucher_pipeline、test_company_views、test_company_vouchers、test_bank_vouchers、test_company_month_review、test_workspace_p3、前端类型与测试、构建和 voucher_pipeline_e2e.mjs。检查原票、回单、借贷金额、返回上下文和实际写出的月份。

## 2026-12-19 月度核对、收付款分摊与凭证追溯

[WS-16](../PRODUCT_BACKLOG.md#ws-16) 从 `MonthReview`、`PaymentAllocation`、`SalePlanLookup` 和 `companies.py` 进入。联动 `company_month_review`、`company_views`、`company_settlement`、`company_receipts`、`company_deduction` 与 `source_move`。先读[做账](rules/BOOKKEEPING.md)、[页面](rules/WEB_UI.md)、[成本](rules/COST_ANALYSIS.md)及[监控](rules/MONITORING.md)规则。最低运行 `test_company_month_review`、`test_company_settlement`、`test_company_views`、`test_source_move`、`test_workspace_p3`、`test_invoicing_workflow`、`month-review.spec.ts` 和下列月度回归。在隔离公司检查刷新后分摊、撤回、归期、按项目反查及五种外观双尺寸，核对原件与审核表未变化。`invoicing_drafts_e2e.mjs` 在回执生成后导入一张同票号异数量的合成销项票，核对历史计划入口及只读差异。

## 2026-12-18 月度资料核对与开票衔接

从 MonthReview、SourceCoverage、CompanyPayroll、DirectoryPanel、InvoicePreviewZoomStage 和 CostCart → DraftDesk 进入。联动公司检测、属期与银行版式、预览任务、单票只读候选。遵守页面、做账、成本与监控规则。最低回归 test_company_setup、test_company_payroll、test_file_preview、test_workspace_search_and_files、test_invoicing_workflow、文档与前端契约、全量 Vitest、类型检查和构建。用 scripts/dev 下 month_review_e2e、workspace_p3_e2e、cost_v2_e2e、invoicing_drafts_e2e、classic_home_e2e、wave4_native_skins_e2e 核对隔离公司与各外观。

2026-12-15/16 收口（`codex/v1.2-closure`，已合流本地 N2）：成本参考状态/空白分组见 `test_summary_and_costs`；公司三字段与公司级解读笔记（该次收口为 20 条路由，当前开发线含目录共 21 条，含只读来源拦截、共享写锁、回收站禁永久删除与前端显式作用域/弹窗快照）见 `api/routes/tax_kb.py`；单票 `storage` fail-closed 容量与原子预检历史卷在 `services/invoicing_staging.py`；三类辅助模板（防公式注入与 `all_text` 读回）在 `invoicing/templates.py`；装饰皮肤 `:where` 隔离与五外观 Chrome 回归见 `scripts/dev/cost_v2_e2e.mjs` / `wave4_native_skins_e2e.mjs` / `classic_home_e2e.mjs`。最低跑相关 pytest、全量 Vitest、`vue-tsc`、`vite build`、`ruff check src tests scripts` 与 `mypy`（含 `check_untyped_defs = true`）。

2026-12-14 [统一成本工作台](INTERFACES_AND_FLOWS.md#cost-wave2)先读[页面](rules/WEB_UI.md)、[成本](rules/COST_ANALYSIS.md)及[设计标准](../design/WORKSPACE_UI_STANDARD.md)。从 `CompanyCostsV2` 定位 `CostLedgers/CostEvidence/CostEdit/CostCart/CostRules`。核对版本、公司隔离、只读来源、双模板与未知写入回读。最低执行前端类型检查、全量 Vitest、构建、`test_workspace_frontend.py`、`test_frontend_contract.py`、`test_browser_e2e.py`、文档契约及 `scripts/dev/cost_v2_e2e.mjs` 五外观双尺寸。

连接外部客户端见[配对与自检](../AGENT_ACCESS_DESIGN.md#connect)。本页面向维护代码和文档的 Agent。

<a id="task-start"></a>

## 新任务与接手

1. 完整读 [AGENTS.md](../../AGENTS.md)。先执行 `git status --short --branch --ignored` 和 `git rev-parse HEAD main`，记录工作树、起点与已有修改。涉及已发布或待开发状态时，对照[实现状态](../../IMPLEMENTATION_STATUS.md)、[分支归属](../BRANCH_STATUS.md)、本地源码和测试，区分发布版、集成分支与未提交改动。
2. 接手时按[交接协议](../AGENT_HANDOFF.md)读取明确任务的摘要，按需展开约束和未完成项。认领后对照实际差异，先核对上轮缺失的文档与验证。新改动任务在编辑前登记本工作树，保留首次快照。只读问答无需新建记录。
3. 按下表选择所有命中项，完整读对应规则和任务行。跨模块、架构、数据链、启动、监控或发布任务先读[架构总入口](../DEVELOPMENT_ARCHITECTURE.md)。按 AGENTS 要求补齐真值文档，列明上下游、需保留的行为和最低验收范围。范围扩大时补读。
4. 在[收尾清单](#task-closeout)选出本次要同步的文档。修改时一并回填，交接或结束前按实际差异复核。

<a id="task-etax"></a>

## 电税只读前后端（AUTO-04 / BE-P4-06）

前端从 `AutomationEtaxReadonlyView`、`etax/EtaxDesk`、`etax/useEtax.ts` 与 `api/etaxReadonly.ts` 进入，核对公司隔离、服务器来源禁写、缺清单不冒零、异常红灯不可绕过、身份切换 409 熔断、预览失效与超时/冲突只读查 `applied_previews` 恢复。后端从 [etax 接口](INTERFACES_AND_FLOWS.md#etax-flow) 进入 `EtaxReadonlyService`，联动公司账簿、抵扣、凭证、B8、工资社保与 TAX-01 cache.search。最低执行前端类型检查、全量 Vitest（含 `etax-readonly.spec.ts`）、构建、`scripts/dev/etax_readonly_e2e.mjs`（三外观双尺寸）及 `test_etax_readonly`、`test_workspace_frontend`、`test_frontend_contract`、`test_browser_e2e`、`test_workspace_p2`、`test_company_salary`、`test_tax_kb`、`test_appstate_service_wiring`、`test_api_contract`、`test_development_documentation` 和 Ruff、compileall、差异检查。

<a id="quick-lookup"></a>

## 按问题快速定位

从[开工步骤](#task-start)进入。目录与配置任务同时核对[目录规则](FILE_MAP.md#directory-rules)。Git 操作另读 [Git 细则](../GIT_BRANCH_WORKTREE_FORK_GUIDE.md#git-rules)。

| 问题/改动关键词 | 必须读取的功能规则 | 代码、联动与验收入口 |
|---|---|---|
| 电税只读、预填分差、异常凭证与回写（AUTO-04） | [税务](rules/TAX_WORKBENCH.md)、[做账](rules/BOOKKEEPING.md) | [电税只读前后端](#task-etax) |
| Agent MCP、CLI、配对/吊销、访问规则、授权等待、脱敏、客户端适配器、预制任务与回执、事件等待/订阅、审计与 Vue 管理/审批界面（BE-P4-01/02 + N1-2） | [Agent 接入](rules/AGENT_ACCESS.md)、[做账](rules/BOOKKEEPING.md)、[页面/API](rules/WEB_UI.md)、[发行](rules/RELEASE.md) | [本机 Agent 网关](#task-agent-access) |
| 开源支持、陪伴天数与二维码（WS-18） | [页面](rules/WEB_UI.md)、[设计](../SPONSOR_DONATION_DESIGN.md) | [设置](#task-settings)、[官网](#task-website)、[工作区](#task-workspace-frontend) |
| 建议与反馈、Issue、中转、About 技术详情、关于页升级/隐私/致谢/诊断脱敏（`WS-14`） | [页面](rules/WEB_UI.md)、[反馈设计](../FEEDBACK_DESIGN.md)、[设置与关于架构设计](../SETTINGS_ARCHITECTURE_DESIGN.md#ws-14-about-design) | 本页“2026-11-19 应用内建议与反馈”、[8. 设置、偏好、诊断与 WebUI 关闭](#task-settings)、[13.1 About、更新 Feed 与平台安装](#task-release) |
| 税务法规/笔记/画像 MCP 与人工确认提案（BE-P4-04 / TAX-02） | [税务](rules/TAX_WORKBENCH.md)、[Agent 接入](rules/AGENT_ACCESS.md)、[页面/API](rules/WEB_UI.md) | [TAX-02 MCP 工具组](#task-tax-mcp) |
| 公开税务知识库、12366 问答、全局解读笔记、阅读器 | [税务](rules/TAX_WORKBENCH.md)、[页面](rules/WEB_UI.md) | [知识库与笔记](#task-tax-kb) |
| 税务计算器、公司绑定、规则包、政策来源、征期与申报表映射、D0—D5 | [税务设计](rules/TAX_WORKBENCH.md) | [税务计算器与公司资料设计](#task-tax) |
| PDF/OFD/XML/OCR、金额异常、购销方错位 | [提取与分类](rules/INVOICE_EXTRACTION.md) | [3. 发票提取与金额准确性](#task-extraction) |
| 票种、大类、业务样式、同票格式冲突 | [提取与分类](rules/INVOICE_EXTRACTION.md) | [4. 发票分类与同票家族](#task-classification) |
| 购方档案、税收编码改码、草稿计划、已开票回采 | [页面](rules/WEB_UI.md)、[成本](rules/COST_ANALYSIS.md)、[税务](rules/TAX_WORKBENCH.md) | [开票业务层](#task-invoicing) |
| 成本明细、均价、税额校验、加价与已开数量 | [成本](rules/COST_ANALYSIS.md)、[页面/单据/预览/皮肤](rules/WEB_UI.md) | [5. 成本明细、均价和开票参考](#task-costs) |
| watch_dir、workspace、目录切换与路径归属 | [监控与关闭](rules/MONITORING.md)、[页面/单据/预览/皮肤](rules/WEB_UI.md) | [6. 目录、配置与 TargetProfile](#task-paths) |
| 漏同步、ready、手改、启动慢、停止监控 | [监控与关闭](rules/MONITORING.md) | [7. Monitor、文件事件和后台同步](#task-monitor) |
| 关闭系统、keep_monitor、偏好与诊断 | [监控与关闭](rules/MONITORING.md)、[页面/单据/预览/皮肤](rules/WEB_UI.md) | [8. 设置、偏好、诊断与 WebUI 关闭](#task-settings) |
| 删除所选、回收站/废纸篓、确认与断线结果 | [页面](rules/WEB_UI.md)、[监控](rules/MONITORING.md)、[Windows](rules/WINDOWS.md)、[macOS](rules/MACOS.md) | [勾选工作流](#task-selection-workflow) |
| 临时识别、临时文件线程、拖放排序与源失效 | [页面](rules/WEB_UI.md)、[提取](rules/INVOICE_EXTRACTION.md)、[宿主](rules/TAURI_HOST.md) | [临时识别](#task-temporary) |
| JS/CSS、资源缓存、目录草稿、SSE、滚动与表格 | [页面/单据/预览/皮肤](rules/WEB_UI.md) | [9. 前端页面与静态资源](#task-web) |
| Vue 工作区前端、`frontend/`、`web/static/app`、`/workspace` | [页面/单据/预览/皮肤](rules/WEB_UI.md)、[前端设计标准](../design/WORKSPACE_UI_STANDARD.md)（强制） | [9.2 Vue 工作区前端](#task-workspace-frontend) |
| 独立官网、介绍页面与打包白名单 | [页面/单据/预览/皮肤](rules/WEB_UI.md)、[构建与发行](rules/RELEASE.md) | [9.1 独立产品官网](#task-website) |
| 大列表卡顿、索引停止、入库/出库、批量队列 | [页面/单据/预览/皮肤](rules/WEB_UI.md)、[成本](rules/COST_ANALYSIS.md) | [10. 入库单与出库单](#task-documents) |
| 勾选合计、搜索税率、来源追溯、超过100份预览、OFD 缺字、打印空白/漏页 | [页面/单据/预览/皮肤](rules/WEB_UI.md) | [10.1 发票预览与批量打印](#task-preview) |
| 凭证、科目映射、审批、迁移、导出、批次、捷锐 | [做账](rules/BOOKKEEPING.md) | [10.2 业务资料夹与做账 W8/W9](#task-bookkeeping) |
| 网银文字 PDF、整月核对、回单字段、Agent 映射 | [做账](rules/BOOKKEEPING.md)、[页面](rules/WEB_UI.md)、[Agent](rules/AGENT_ACCESS.md)、[发行](rules/RELEASE.md) | [银行版式](#task-bank)、[只读网关](#task-agent-access) |
| 银行对账单、电子回单、余额勾稽、回单匹配、建议分录、脱敏底稿、参考凭证草稿、捷锐导入文件、做账习惯 | [做账](rules/BOOKKEEPING.md) | [10.3 银行流水底稿与凭证草稿](#task-bank) |
| 公司清单、原生公司目录选择 / 新建向导 / 映射（WS-02）、多公司工作区后端（WS-07）、资料放置与票面引导、标准子目录检测与补建、纳税人身份生效期 | [做账（公司清单）](rules/BOOKKEEPING.md#company-registry)、[监控与关闭](rules/MONITORING.md)、[页面/API](rules/WEB_UI.md) | [10.4 公司清单（WS-07）](#task-companies) |
| 明暗切换、no_skin、皮肤 ZIP 与字体资源 | [页面/单据/预览/皮肤](rules/WEB_UI.md) | [11. 皮肤系统](#task-skins) |
| BAT/PS1、PowerShell、端口、中文路径、Tk | [Windows](rules/WINDOWS.md)、[监控与关闭](rules/MONITORING.md) | [12. Windows 正式入口与平台交互](#task-windows) |
| NSOpenPanel、WKWebView、TCC、SwiftUI/Sparkle | [macOS 参考壳](rules/MACOS.md)、[监控与关闭](rules/MONITORING.md) | [12.1 macOS 壳、构建握手与原生桥接](#task-macos) |
| Tauri、desktop/browser、Host RPC、所有权与退出 | [Tauri 宿主](rules/TAURI_HOST.md)、[构建与发行](rules/RELEASE.md) | [13. 公开基线与新平台构建](#task-tauri) |
| 构建、签名、公证、RC、SBOM、receipt、Feed/updater | [构建与发行](rules/RELEASE.md)、[Tauri 宿主](rules/TAURI_HOST.md) | [13.1 About、更新 Feed 与平台安装](#task-release) |
| 路由、返回字段、SQLite、仓储与跨层接口 | [页面/单据/预览/皮肤](rules/WEB_UI.md) | [14. API、SQLite 与存储基础设施](#task-api) |
| 跨 Agent 接手、线程链接/ID、摘要 token、写盘、检查点、便携工具 | [交接协议](../AGENT_HANDOFF.md) | [开发工具交接](#task-handoff) |
| 开工阅读、收尾补漏、文档导航、规则与地图维护 | [AGENTS.md](../../AGENTS.md) 与被修改专题 | [文档治理](#task-governance) · [收尾清单](#task-closeout) |
| 未来功能、设计稿与原型、待开发优化、待修复缺陷、下个版本做什么、需求登记与排期 | [未来工作总览](../PRODUCT_BACKLOG.md)（先看“设计稿与原型索引”，再按条目编号查找，读条目“影响范围”列出的功能规则）；后端开工见[后端分阶段 Codex 开工规格](../POST_V1_BACKEND_CODEX_SPEC.md) | 条目内“影响范围”与对应任务行 |
| 服务器链接（SMB/SFTP）、增量缓存与容量治理（WS-08/09、ENG-09） | [监控](rules/MONITORING.md)、[页面](rules/WEB_UI.md) | [服务器链接与增量缓存](#task-source-cache) |
| 合成浏览器 E2E 门禁（ENG-05） | [页面](rules/WEB_UI.md)、[监控](rules/MONITORING.md) | [合成浏览器 E2E](#task-browser-e2e) |

<a id="task-agent-access"></a>

### 本机 Agent 网关（AGENT-01 / BE-P4-01 & N1-2）

预制任务涉及 `mcp/presets.py`、`services/agent_presets.py`、`api/routes/agents.py`、`platform/windows.py::open_preset_client`、`AgentPresetTasks.vue`。检查同源、系统派发、不可重放和超时后的手动交接。增跑 `tests/test_agent_presets.py`、前端 `n1-automation-agent-ui.spec.ts` 与 `scripts/dev/n1_automation_agent_e2e.mjs`。客户端发现、实际工具调用、自然语言选择与桌面唤起分开验收。涉及版本联动时必须覆盖 `test_mcp_stdio.py` 的跨网关重启、`test_agent_adapters.py` 的三端托管刷新、`test_release.py` 的 MCP 构建身份与归档内容，并检查新旧会话的工具目录。

先读[Agent 接入规则](rules/AGENT_ACCESS.md)与[接入设计 §1–7、§9](../AGENT_ACCESS_DESIGN.md)。后端入口 `services/agent_gateway.py`（独立生命周期、L0 服务复用与授权等待）、`agent_store.py`（凭据与双锁 CAS）、`agent_policy.py` / `agent_redaction.py`（范围与返回过滤）、`mcp/` / `cli.py`（stdio 和单次调用）、`platform/agent_pipe.py`（Windows SID）、`agent_adapters.py` / `api/routes/agents.py`（管理）；前端入口 `frontend/src/stores/agents.ts`、`SettingsAgentPanel.vue`（`#agent`）、`AgentApprovalModal.vue`（全局 SSE 询问卡片）与 `AgentActivityModal.vue`（分页活动审计）。最低专项为 `test_agent_gateway`、`test_agent_policy`、`test_agent_adapters`、`test_agent_activity`、`test_mcp_stdio`、`frontend/tests/{settings,n1-automation-agent-ui,tax-proposal-approvals}.spec.ts` 及 `scripts/dev/n1_automation_agent_e2e.mjs`；相邻跑 `test_api_contract`、`test_workspace_frontend`、`test_frontend_contract`、`test_development_documentation` 及 ruff、compileall、diff、Vue typecheck/build 门禁。适配器入口白名单与共享 Build ID 必须联动；已测客户端范围见[联调记录](../AGENT_ACCESS_DESIGN.md#client-acceptance)，桌面流程、Windows 管道及成品按[待验清单](../MIGRATION_GAP_CHECKLIST.md#agent-gaps)分别核对。

BE-P4-02 先读[接口与活动契约](INTERFACES_AND_FLOWS.md#agent-events-activity)及[监控规则](rules/MONITORING.md)。入口是 `AgentGateway._wait_events/_audit`、`SQLiteRepository.scoped_event_headers/list_agent_activity`、MCP 资源注册、`GET /api/v1/agents/activity` 与 `AgentActivityModal.vue`。最低验收加入 `tests/test_agent_activity.py` 与 `frontend/tests/n1-automation-agent-ui.spec.ts`，相邻跑现有 Agent、monitor、API/SSE 与支持包回归。

<a id="task-source-cache"></a>

### 服务器链接、增量汇总与容量治理（WS-08/09、ENG-09）

入口：`storage/parse_cache.py`、`storage/generations.py`、`storage/source_cache.py`、`projections/incremental.py`、`services/source_worker.py`、`services/sources.py`、`api/routes/sources.py` 及 Vue `stores/sources.ts` / `Server*` 组件。最低验收：`test_cache_governance`、`test_incremental_projections`、`test_server_sources`、`test_sftp_source`、`server-sources.spec.ts`、`test_company_refresh`。BE-P3-01 凭据变更同时读[宿主规则](rules/TAURI_HOST.md)，执行 `test_tauri_host_rpc`、`test_ws14_about_and_redaction` 与 Cargo 测试，分别核对存取/替换/撤销、拒绝旧身份及导出包泄漏。

BE-P3-02 跨模块只读绑定先读[服务器设计 §12](../SERVER_CONNECTION_AND_CACHE_DESIGN.md#read-only-source-bindings)、[做账](rules/BOOKKEEPING.md)与[成本](rules/COST_ANALYSIS.md)。从 `SourceService.company_bindings`、`services/source_binding.py`、`CompanyViewService._invoice_source` 进入，核对公司目录、账簿、项目、成本 V2、勾稽及本机人工状态 CAS。至少跑 `test_source_bindings`、`test_server_sources`、`test_company_views`、`test_company_{ledger,projects,costs,inventory,refresh}`、`test_cost_reconciliation`、`test_appstate_service_wiring`、`test_development_documentation`、全量 pytest 和 Vue 资源门禁。实服、原生选择器及正式打包需另验。

BE-P3-03 的游标先读[服务器设计 §7、§11](../SERVER_CONNECTION_AND_CACHE_DESIGN.md#source-change-cursor)，从 `storage/source_adapters/__init__.py::ChangeCursorProtocol`、`storage/source_journal.py`、`source_worker.synchronize_cursor` 和 `SourceService._commit` 进入。最低专项 `test_source_change_cursor`，与 `test_server_sources`、`test_sftp_source`、`test_source_bindings`、`test_cache_governance`、`test_company_refresh`、接口/装配/文档门禁及 `server-sources.spec.ts` 交叉回归；断档和权限回退、下载/投影失败、原子替换前后重启须有断言。合成适配器结果不计真实协议验收。

<a id="task-tax-kb"></a>

### 税务公开知识库 K1 / K1.5（TAX-01 / W0-4）

先读[税务规则](rules/TAX_WORKBENCH.md)与[知识库设计 §2–§4、§6–§7](../TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md)。后端入口 `storage/tax_kb_cache.py`（表结构、LRU、钉选、机检）、`storage/tax_kb_notes.py`（全局与公司级 `.md` 笔记仓储，REST/MCP 双格式互通、PUT/DELETE `?revision=` CAS、回收站禁降级永久 `unlink()`、悬空与祖先符号链接防护及审批收据）、`services/tax_kb_providers.py`（7 根域 `:443` + 36 省 `znhd:8443` 精确白名单、免登录总局法规库 `search5` 在线检索与 `.arc_cont` 正文净化、2 MiB 流式 gzip 解压、9 位 `ssjg` 官方编码的 `12366` 办税日历与地市回退、XSS 清洗、出站防泄漏）、`services/tax_kb.py`（在线/缓存切换、`scope=auto|online|local` 分流、本地精确+本省 `XX0000`+全国 `000000` 匹配、公司级只读来源拦截 `require_local_source`、按目录共享 `RLock`、写后延迟 `pin_related_docs`、`stale_refs` 验鲜）、`api/routes/tax_kb.py`（21 条路由，16 条全局 + 5 条公司级笔记，拒 JSON 重复键）；前端入口 `frontend/src/stores/taxKb.ts`（显式 `noteCompanyId`、容错响应校验与 `scope` 查询范围）、`taxKbMarkdown.ts`（零 `v-html` 与 `[依据：...]` AST）、`TaxFilingCalendarCard.vue`（挂于 `HomeView.vue` 起始页顶部与知识库日历页签）、`WorkspaceSidebar.vue`（常驻直达入口）、`TaxKnowledgeBase.vue`（8 个页签，默认「税费知识库」，含办税日历与解读笔记，顶部联网与缓存设置、查询范围、常用词与待审批条）、`TaxKbReader.vue`（首屏 3 步免配置 AI 辅助卡默认附带原文全文与双标签对照）、`TaxKbNoteViewer.vue`、`TaxKbNoteEditorModal.vue`（打开即快照 `draftCompanyId` 漂移锁存）、`TaxKbInsightModal.vue`、`TaxProposalApprovals.vue`、`SettingsTaxKbPanel.vue`（免登录三源总览与零 `<code>`）与 `WorkspaceModule.vue` 税费三子页签。新增官方主机或检索入口须先实站核验并补合成夹具，测试不得连公网；任何出站或全局笔记文本都要经过 `check_outbound_query`。最低验收 `test_tax_kb`、`test_tax_kb_notes`、`test_appstate_service_wiring`、`test_development_documentation`、`frontend/tests/{tax-kb,tax-proposal-approvals,settings}.spec.ts` 及 `scripts/dev/wave0_sources_taxkb_e2e.mjs`（三外观含起始页日历与卡片右边界防溢出）。TAX-02 后端状态见 [税务 MCP 工具组](#task-tax-mcp)。

TAX-03/04/05 接续先读[待办](../PRODUCT_BACKLOG.md#tax-03)、[TAX-04 后续分阶段方案](../PRODUCT_BACKLOG.md#tax-04-follow-up)、[页面规则](rules/WEB_UI.md)和[官方协议复核](../TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md#tax-04-verification)。新增或修改月历、来源、排序需覆盖闰月和同日多事项、300 ms 与键盘点击、显式本地无出站、无日期排序、两项 12366 正文和官网链接。最低保留上述后端与前端测试、Vue 类型检查与构建、`test_workspace_frontend.py`、`test_api_contract.py` 及三种外观双尺寸的合成 Chrome 流程。增加列表八个栏目逐个测量、首屏检索、排序前后日期、拒绝请求无旧卡片和窄屏 A/B 标签。TAX-04 继续覆盖分源官网翻页、错页重试、跳末页、回读定位、总局加本地范围、13 地入口、详情文号、动态正文空值与编号错配。gzip 必须由默认 HTTPS 传输到请求 hop 的完整离线链路验证，12366 日期与效力映射使用法规及非法规混合样本，按 `ZLFLAG` 检查 `ZLBFRQ` / `ZLFBRQ`，确认单源自定义排序只重排当前页且不改变官网分页。`flag=5` 动态契约须按官方响应夹具验收。知识库列表及跳页现跑五外观双尺寸，检查首条阅读按钮、顶部回车跳页、五栏目类型、地区范围、有限结果提示、空正文失败后同篇官网入口与重试。官网人工抽查与离线夹具分开记录。目录与附件先看 `services/tax_kb_catalog.py`。连接复用见 `services/tax_kb_http.py`，覆盖代理及站点隔离、过期、断流不重发、关闭回收和逐次解析。检验 15 个查询范围、旧默认地区保留、常用词本地增删与键盘焦点、全文解读与精简提问。回归总局、江苏、上海的站点与范围、清空保留地区、换站丢弃迟到目录、按页排序与总数变化。验证目录过期、表证单书身份、附件过滤与清单失败、未缓存引文按点击打开、v2 只读字节不变和 v3 迁移。改动后运行 `test_etax_readonly`、`test_tax_mcp_tools` 和上述回归。

<a id="task-tax-mcp"></a>

### 税务知识与画像 MCP（TAX-02 / BE-P4-04）

2026-12-22 接续 `TAX-06` 新增 `mcp/prompts.py`（5 个只读财税固定提示词及 `prompts/list`/`get`）、`invoicehub.get_tax_calendar`（统一集成线总工具数 29 项，含 `bank_layout_preview` 与 4 项预制任务）、三代官方 `SKILL.md` 升级兼容与前端 `taxKbPrompts.ts` / `TaxAgentPromptExamples.vue`（「试试这样用」卡片，分别挂于 `SettingsAgentPanel.vue` 与 `TaxKnowledgeBase.vue` 顶部可折叠区）；最低验收补充 `test_agent_policy.py`、`test_agent_adapters.py`、`frontend/tests/{tax-kb,n1-automation-agent-ui}.spec.ts` 与 `wave0_sources_taxkb_e2e.mjs` / `n1_automation_agent_e2e.mjs`。

2026-12-18 联动验收增加 `test_agent_policy.py` 的公开原文与私有同名字段隔离、`test_agent_gateway.py` 的本地翻页、临时授权、批准时规则与标签复查、来源和钉选，以及 `n1_automation_agent_e2e.mjs` 中已打开全局笔记列表的自动刷新。

入口为 `mcp/tools.py`、`mcp/prompts.py`、`mcp/protocol.py`、`services/agent_gateway.py`、`services/agent_redaction.py`、`services/agent_adapters.py`、`storage/tax_kb_notes.py`、`storage/tax_kb_cache.py` 与 `api/routes/agents.py`。法规正文不得静默截断；公司数据始终受 Agent L0 policy/redaction；提案在批准前不写入，审批时复核策略 revision、TargetProfile、PII、法规哈希/效力/修订关系与笔记 revision CAS。最低验收 `test_tax_mcp_tools.py`、`test_agent_gateway.py`、`test_agent_policy.py`、`test_agent_adapters.py`、`test_mcp_stdio.py`、`test_tax_kb.py`、`test_tax_kb_notes.py` 及 Ruff/compileall。税务知识库内嵌审批卡片、全局 `AgentApprovalModal.vue`、设置 `#agent` 管理页与「试试这样用」引导均已通过合成 Chrome E2E；真实官方站、三客户端实机端到端与发行验收另行记录。

<a id="task-invoicing"></a>

### 开票与用票确定性业务层（AUTO-02 / BE-P4-05）

界面从 `AutomationInvoicingView`、`invoicing/DraftDesk` 与 `api/invoicingDrafts.ts` 进入。核对公司隔离、写后只读恢复、逐票改码及分批续开。除下列后端验收外，运行类型检查、全量 Vitest、构建、工作区和前端契约测试以及 [单票 Chrome 回归](../BROWSER_E2E.md)。

先读[开票业务层设计](../INVOICE_BUSINESS_LAYER_DESIGN.md)、[模板化批量开票 Skill](../skills/etax-batch-invoice-template/SKILL.md)与[成本规则](rules/COST_ANALYSIS.md)。入口 `src/invoice_hub/invoicing/`、`services/invoicing_automation.py::verify_draft_exact_match` 与 `InvoicingAutomationService.prepare_cost_bound_selections`：草稿读回逐行严格全等；草稿选择从 COST-08 服务端重读并校验公司/来源 revision，身份和剩余量只从服务端视图回填（HTTP 入口 `api/routes/invoicing.py` 共 12 条路由含 `GET .../storage`；核准档案与计划见 `services/invoicing_plans.py`；读回、暂存、2 MiB fail-closed 容量查询、原子预检历史分卷（根目录 `expected_identity` + 逐卷读回 + 终态 `draft_revision == 3`）和确认见 `services/invoicing_staging.py` 与 `services/cost_reconciliation.py`；`DraftPlan.vue` 另只读读取电税 `credit_quota` 参考并区分 `ETAX_RECOVERY_REQUIRED`，`DraftDesk.vue` 在写入/确认后刷新容量并区分 `warning`/`blocked`）；规则改 `rules.py` / `red_letter.py` / `usage_risk.py`（含 `INV-B01`–`B10` 与 7 类特定业务），新增或改写规则码须同步 `explanations.py::EXPLANATIONS`；模板改 `templates.py`（支持用户提供的空白 `pt:20260401`、`mx;20250501` 及 `invoice_booking`/`invoice_verification`/`customs_payment` 动态定位，防公式注入、`cell.data_type="s"`、`all_text` 读回、真实日历日期、`re.ASCII` 与拒 `-0.00`，不内置官方二进制模板）。最低验收 `test_invoicing_rules`、`test_invoicing_templates`、`test_invoicing_staging`、`test_development_documentation`。税率、扣除率、编码简称等政策值须经[税务规则](rules/TAX_WORKBENCH.md)签署后由调用方传入。第 2 部分另跑 `test_invoicing_workflow`、`test_api_contract`、`test_cost_reconciliation`、`test_source_bindings` 和 `test_cost_invoicing_bridge`，覆盖分批核销、断线列表、历史分卷、税额逐行相等与 JSON 媒体类型。见[接口契约](INTERFACES_AND_FLOWS.md#invoice-draft-flow)。

<a id="task-browser-e2e"></a>

### 合成浏览器 E2E 门禁（ENG-05）

入口：`scripts/dev/browser_e2e.mjs`、`browser_e2e_support.mjs`、三组 `*_e2e.mjs` 与 CI `browser-e2e` 作业，详见 [浏览器回归说明](../BROWSER_E2E.md)。最低验收：`test_browser_e2e`、`pnpm --dir frontend run test:e2e --repeat 3 --verify-refresh-guard`。

先用本表定位；关键词不明确时运行 `rg -n '<症状或符号>' docs/architecture/`，沿命中规则 → 任务行 → FILE_MAP → 当前源码/测试核实。后端返回字段变更也必须读页面/API 消费规则；涉及宿主、原生能力或成品时，追加对应平台和发行规则。未命中现有行的任务先确认其所属模块，再补导航，不能跳过适用规则。

功能规则只在所属 `rules/*.md` 维护正文；下方历史条目、摘要和实现说明用于定位，不能把摘要当成完整规则，也不能把历史验收当作本次结果。

<a id="task-tax"></a>

## 税务计算器与公司资料设计入口（2026-09-11）

必读功能规则：[税务设计](rules/TAX_WORKBENCH.md)。

| 导航项 | 内容 |
|---|---|
| 状态 | 完整政策引擎仍为设计与合成原型；B8 已有独立公司记录/显式手工假设基础，不代表 D0—D5 完成；旧 MVP 不在 main，拟议路径不可误认成现有实现 |
| 首先阅读 | [工作台设计](../TAX_WORKBENCH_DESIGN.md)、[税务算法与政策](../TAX_ALGORITHMS_AND_POLICY.md)、[政策来源与核验](../TAX_POLICY_SOURCES_AND_REVIEW.md)、[价值评估与就绪度](../TAX_WORKBENCH_VALUE_AND_READINESS.md)、[公开知识库与 MCP 联动](../TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md)，再核对 `services/dossier.py::BusinessDossierService.business_dossier_root/_scan_business_dossier`、`services/company_tax.py` 与 W8/W9 现有边界 |
| 修改入口 | D0 审查迁入旧计算器；D1 独立 router/模型/引擎/弹窗；D2 独立公司绑定、税费种认定录入、只读适配；D3 月季税额、申报表映射、征期提醒与留存备查；D4 后台任务；D5 规则包治理与政策中心 |
| 必须联动 | 来源、规则与解释共源；当前 `watch_dir` 隔离；前后端、静态版本、build/package data 与握手能力清单；公司原生选择需联动 `platform/windows.py::pick_directory`、Python/Rust Host RPC 枚举及 `select_path`、tax picker route、平台架构 |
| 最低验收 | 设计文档链接/结构、原型语法；正式实现按 D0—D5：数学/政策边界、API、资料身份、快照、取消、真实桌面/窄屏/皮肤/恢复入口及适用包数据；D2 覆盖双平台 desktop/browser 原生单目录选择、取消/失败/超时、重复点击、迟到返回与待保存隔离；D3 起覆盖跨期例与政策变更例、表式改版后映射 stale、征期未核验不显示推算日期、留存清单来自实际引用 |
| 高风险提醒 | 不恢复整份旧工作区；不沿用错误税目或旧政策；文件夹默认空；未知不为零；只读归集不授权账套写入或报税；所有自动结果有证据和覆盖范围；不出筹划方案、不替用户选口径；视频号与自媒体只进线索箱，只有 A 级官方原文可进规则包 |

2026-12-01 设计补充（2026-12-03 修订）：新增[公开知识库、12366 问答与 Agent MCP 联动设计](../TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md)（[TAX-01](../PRODUCT_BACKLOG.md#tax-01) / [TAX-02](../PRODUCT_BACKLOG.md#tax-02)），确立双核税务工作台路线——2026-12-03 修订为**联网优先按需访问（官方域名白名单 / 可选轻量索引，零企业 PII 出站）+ 适量有界离线缓存（`runtime/local_state/tax_kb/cache.sqlite`，默认 64 MiB LRU + 钉选与 FTS5 缓存子集检索，断网降级明示）**，并保持模式 1（Vue 3 双栏原文与三层解读卡 + 外部 Agent MCP L0 只读全文直塞与脱敏画像工具组，不内置模型）。严禁把全文缓存库提交进公开 Git 树、严禁混用 A/B 权威级与 `ai_draft` 草稿、严禁 LLM 口算税额或替代人工签署规则包。

2026-09-12 决策补充：新增[价值评估与就绪度](../TAX_WORKBENCH_VALUE_AND_READINESS.md)，记录会计痛点、计算器就绪度（生产代码为零、原型不进行金额运算）、草稿定位核查结论、政策中心价值判断与最小可用形态。**开工前先读该页**：D0 不得假定旧草稿可直接迁入；政策中心只做订阅提示、覆盖声明与差异展示，不写解读；投入前先写假设与停止条件。

2026-09-12 设计补充：新增[政策来源与核验](../TAX_POLICY_SOURCES_AND_REVIEW.md)（A/B/C/D 来源分级、四层政策中心、变更流水线与签署流程）与「从测算到申报」三项交付物——申报表映射（绑定表式版本，改版后 stale）、征期与申报期限（记录来源与核对日期）、留存备查清单（来自实际引用的规则与证据）。D2 增加税费种认定录入与票据差异对照，D3 增加映射、征期、备查与税会差异台账，D5 按来源分级与签署流程实施。缺表式样例时只输出测算金额，不输出行次。

D1 补充入口位置偏好：约 20px 图标、32px 可见按钮、44px 有效点击区；悬浮/首页置顶栏互斥；置顶图标固定在首页按钮左侧、整组模块导航之前，纵向居中。修改时联动现有 preferences allowlist/仓储、首页置顶导航与计算器控制器；最低覆盖入口唯一、切换保留草稿、保存失败恢复、拖动阈值、视口约束与重置，原型不代表偏好已接入产品。

D1 紧凑布局验收增加常见短窗口下 20 键无需下划、背面长解释不撑高正面、结果独立滚动与低高度横屏排列；自定义税率覆盖 0/100 边界、四位小数、空白/负数/指数/超精度、预设切换、假设标记与重算失效，生产算法仍在后端。

2026-09-08：[`v0.3.0-alpha.2` 双平台预览](https://github.com/FallenStudio/InvoiceHub/releases/tag/v0.3.0-alpha.2) 已按所有者确认的验收范围发布。Windows x64 portable ZIP 与 macOS arm64 preview DMG 同源，包含校验和、收据和平台 Python SBOM；Mac 离线核验与实际默认配置验收通过，隔离 HOME 自动烟测仍未通过，未启用安装 updater 或更新 Feed。精确发布身份和限制见[分支与发布记录](../BRANCH_STATUS.md)。


大列表/单据缓存入口：`services/document_index.py`、`DocumentService.document_state/document_outbound_preview`、documents index API、`page-documents.js/page-index.js`、`large-lists.css`。最低验收 `tests/test_document_index.py`、`tests/test_documents.py`、前端/Node 及 7,003 条浏览器场景：停止/恢复、变更/删除、目录隔离、旧任务拒绝、健康接口、两款皮肤和恢复入口。解析字段语义变化需递增缓存版本。

首页搜索范围任务：`services/invoice_list.py::InvoiceListService._filter_invoice_items`、`api/app.py::invoices`、`index.html` 与 `page-index.js` 联动；最低覆盖大量合成记录的 invoice/filename/all、缺省兼容、非法枚举、组合筛选、统计/空结果、重置及旧响应拒绝，并复验默认外观、两款皮肤和 `no_skin=1`。修改脚本必须更新首页版本参数与静态契约。

2026-09-07 图标/桌面整合入口：`services/app_icons.py`、`platform/host_rpc.py`、`src-tauri/src/app_icon.rs`、设置外观和皮肤页；最低检查 `test_app_icon.py`、`test_tauri_host_rpc.py`、`test_desktop_icon.py`、Tauri lifecycle/Windows marker 契约及四款图标 DOM。同步进度与启动恢复需联动 monitoring、API、首页/成本页、Windows 启停模块与各自契约。打包前同时核对最新前端和已完成桌面分支功能，不能仅按某一分支日期判断新旧。

## 1. 按问题定位源码与测试

从[文件地图](FILE_MAP.md)查文件职责，用[接口流程](INTERFACES_AND_FLOWS.md)追踪页面、API、事件和产物，用[数据算法](DATA_AND_ALGORITHMS.md)核对字段、公式和失败策略。旧工作区故障按 AGENTS 的顺序回溯至 `docs/legacy/OLD_WORKSPACE_CHANGELOG_INDEX.md`。不得引入私有原文。

## 2. 基线和验收

功能开发须核验当前分支、`origin/main` 与 GitHub 实际引用。未核实远端时明确注明。最低测试只覆盖所列路径。跨两个以上业务模块、改变共享字段、状态、公式或用户可见行为时，收尾应运行完整 pytest 和 `compileall`。平台与成品仅按实际执行范围记录。

<a id="task-extraction"></a>

## 3. 发票提取与金额准确性

必读功能规则：[提取与分类](rules/INVOICE_EXTRACTION.md)。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 数据算法第 7 节；接口流程第 6.4 节；[提取与分类](rules/INVOICE_EXTRACTION.md) |
| 首要入口 | `extraction/parsers.py::extract_invoice_record`、`_record_from_text`、`_record_from_xml`、`_record_from_ofd`、`_normalize_money`、`_extract_pdf_amount_triple`、`_first_money_near`、`_extract_einvoice_value_sequence` |
| 必须联动 | `extraction/__init__.py` 公共导出、`projections/summary.py`、成本元数据、详情/一致性/API 字段；新字段还要改 `domain/models.py` |
| 产物与消费者 | 普通 CSV/XLSX、`GET /api/v1/invoices`、详情、成本校验和一致性报告 |
| 最低自动化 | `tests/test_summary_and_costs.py` 覆盖同页唯一三元组、同行标签、零税、红票、重复明细、两小数拒绝、歧义、不一致、无货币符号、PDF 跨页与 OFD 坐标跨页拒绝；再跑单据索引、分类、API 详情/成本与完整 pytest |
| 真实验收 | 有真实版式时做旧/新影子对照，再检查 CSV/XLSX、列表、详情、勾选合计、成本状态与一致性；不能只看页面一格 |
| 高风险提醒 | 不得用文件名补正文核心字段，不得恢复全文最大金额；主体序列不得产出金额；多个三元组、跨页或算术不一致必须放弃 |

<a id="task-classification"></a>

## 4. 发票分类与同票家族

必读功能规则：[提取与分类](rules/INVOICE_EXTRACTION.md)。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 数据算法第 7.4 节；[提取与分类](rules/INVOICE_EXTRACTION.md) |
| 首要入口 | `extraction/classification.py::classify_invoice`、`canonical_business_type`、`classification_status`；`parsers.py::_pdf_classification`、`_ofd_classification`、`apply_invoice_family_corrections` |
| 必须联动 | `InvoiceRecord`、summary 表头、`InvoiceListService.list_invoices/_build_consistency_groups`（`services/invoice_list.py`）、成本校验字段、index/detail/consistency JS 与模板 |
| 产物与消费者 | 普通汇总四个分类字段、列表筛选、详情、一致性、成本“发票校验”sheet |
| 最低自动化 | 完整 `tests/test_invoice_classification.py`，加 `tests/test_summary_and_costs.py` 的同票纠偏测试、API 一致性测试、前端契约 |
| 真实验收 | 新业务样式必须区分“合成测试通过”和“真实票验证”；检查当前皮肤与 `?no_skin=1` 的徽标/长文本 |
| 高风险提醒 | 大类与业务样式不能合并；公司/项目/商品同名词不能触发业务类型；非空冲突不能被优先级吞掉 |

<a id="task-costs"></a>

## 5. 成本明细、均价和开票参考

2026-12-14 [统一成本工作台](INTERFACES_AND_FLOWS.md#cost-wave2)先读[页面](rules/WEB_UI.md)、[成本](rules/COST_ANALYSIS.md)及[设计标准](../design/WORKSPACE_UI_STANDARD.md)。从 `CompanyCostsV2` 定位 `CostLedgers/CostEvidence/CostEdit/CostCart/CostRules`。核对版本、公司隔离、只读来源、双模板与未知写入回读。最低执行前端类型检查、全量 Vitest、构建、`test_workspace_frontend.py`、`test_frontend_contract.py`、`test_browser_e2e.py`、文档契约及 `scripts/dev/cost_v2_e2e.mjs` 五外观双尺寸。

2026-12-13 [COST-09 / AUTO-05 波次 1](INTERFACES_AND_FLOWS.md#cost-wave1)读[统一设计](../COST_ANALYSIS_UNIFIED_REDESIGN.md)和[成本规则](rules/COST_ANALYSIS.md)。入口为 `routes/cost_workbench.py`、`costs.py` 与 `cost_ledgers/invoicing_suggestions/cost_batches/cost_pending`。联动核准档案、COST-08 和单票桥接。最低回归 `test_cost_workbench/test_source_bindings/test_invoicing_workflow/test_cost_reconciliation/test_cost_invoicing_bridge/test_invoicing_templates/test_appstate_service_wiring/test_development_documentation`。

2026-12-02 成本 V2「库存与开票」与合同价偏差（COST-08 / COST-05）：在下方 V2 入口外定位 `services/cost_reconciliation.py`（独立持久化 `<company_root>/成本开票预估.json`，绝不纳入 `_fingerprint` 或写入 `watch_dir`）、`cost_pricing.py::normalize_contract_reference`、`frontend/src/components/CostStockInvoicing.vue` 与 `CostQuote.vue`；最低增加 `tests/test_cost_reconciliation.py` 与 `frontend/tests/cost-stock-invoicing.spec.ts`，验证四态核销、异常指纹已阅不重弹与对实际毛利/账面库存/做账/v1 快照的零污染边界。

2026-11-21 公司 V2：在下表 v1 入口外定位 `company_costs/cost_pricing/cost_inventory/cost_records/cost_service_costs/cost_reports/cost_export`、`bank.stock_mapping` 与成本路由；联动 `company_inventory/company_views/bank.vouchers`。读本页顶部最新 V2 条目及成本/做账规则，最低增加 `test_cost_v2_extensions/test_company_costs/test_cost_pricing/test_company_inventory/test_bank_vouchers`，保留下表 v1 与完整代际相邻回归。

2026-10-09 分页/渐进读取：同时定位 `storage/read_views.py`、`services/costs.py::CostService.cost_view`、`CostProjectionService.cache_snapshot`、`MonitorState.try_sync_write_lock` 与 page-costs；最低增加 `tests/test_progressive_loading.py` 和 Node 交互回归，真实验收跨页草稿、完整 TSV、旧完整快照与首次临时结果的只读边界。

必读功能规则：[成本](rules/COST_ANALYSIS.md)、[页面/单据/预览/皮肤](rules/WEB_UI.md)。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 数据算法第 8、9 节；接口流程第 3.3、6.6 节；[成本](rules/COST_ANALYSIS.md) |
| 首要入口 | `projections/cost_analysis.py::parse_cost_rows_from_words`、`_cost_validation`、`_select_cost_analysis`、`project_spec_summary`、`_invoice_reference_summary`；`projections/costs.py::CostProjectionService`；`services/costs.py::CostService.cost_snapshot/save_cost_reference_status` |
| 必须联动 | `cost_analysis.py` 与 `costs.py` 的公式/兼容键：状态别名（`normalize_status_fields`）、参考键（含 `codex/v1.2-closure` 统一 `_reference_key_values` 空白折叠分组键与 `_invoice_status()` 动态现算）、加价率与锁定判断已共用 `cost_analysis` 实现；`costs.py` 仍保留 `_decimal_text`（半偶舍入）、`¥100` 容错、`_legacy_plain_reference_key`（保留内部不换行空格）与 `_locked_reference_part`（背景见 [BUG-07](../PRODUCT_BACKLOG.md#bug-07)/[BUG-08](../PRODUCT_BACKLOG.md#bug-08)）；`domain/models.py`、成本 CSV/XLSX 五 sheet、状态 JSON、cost API、page-costs、单据入库来源；纳税人类型以公司清单为准，新增 `CostProjectionService`/`MonitorSynchronizer` 构造必须传入 `company_taxpayer`（`targets/companies.py`） |
| 产物与消费者 | `watch_dir/成本发票明细.csv`、`成本发票汇总.xlsx`、`成本开票状态.json`、详情/选择成本拆分、单据 |
| 最低自动化 | 完整 `tests/test_summary_and_costs.py`，成本相关 `tests/test_invoice_classification.py` 和 `tests/test_api_contract.py`；页面字段变化再跑 `test_frontend_contract.py` |
| 真实验收 | 页面四标签互斥、TSV 复制、行级加价草稿/保存/刷新、实际工作簿五 sheet；真实业务版式检查校验差异 |
| 高风险提醒 | 库存均价与采购算术均价不能混用；已开快照不能随新增明细漂移；默认 8% 只是行级 fallback；销项税率与成本是否含税来自状态 JSON 的 `tax_profile`（缺失 = 一般纳税人 13%），四处公式须一致且改写状态时不能丢 `tax_profile`。销项比对只在手动重新汇总读取开具目录（`projections/cost_outbound.py`，缓存在工作区），必须按销售方过滤非本公司发票，且不得覆盖保存的已开数量；开票参考表列顺序与 `#referenceTable` 列宽同步。品目表（`item_catalog`）参与所有分组：改分组键或状态写入时必须经 `canonical_reference_rows` / `merged_status_item`，且不能丢 `item_catalog` / `reference_exclusions`；开票参考“移除”只排除不删文件。改 `/costs` 静态资源必须升级 `?v=`。旧 schema 修复、状态 JSON 和工作簿写入必须同 monitor 共用所捕获 profile 写锁，且不能阻塞 health 或把旧 profile 完成事件投到新目录 |

<a id="task-paths"></a>

## 6. 目录、配置与 TargetProfile

必读功能规则：[监控与关闭](rules/MONITORING.md)、[页面/单据/预览/皮肤](rules/WEB_UI.md)。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 开发架构第 3.4、6 节；数据算法第 4、6 节；接口流程设置接口 |
| 首要入口 | `targets/paths.py::load_config`、`serialize_config_path`、`target_id_for`、`target_profile_for`、`ensure_runtime_layout`；`AppState.update_settings`（跨域编排）与 `services/settings.py` |
| 必须联动 | Windows 启动/停止脚本的路径解析、monitor control/daemon、CostProjectionService、SkinService、release 默认配置 |
| 产物与消费者 | `config/app.local.json`、runtime、目标 workspace/state/localappdata、普通与成本输出路径 |
| 最低自动化 | `tests/test_paths.py`、设置目录 API 测试、monitoring 路径用例、`tests/test_release.py` |
| 真实验收 | 项目内相对目录、包外绝对目录、中文空格路径、缺失目录、同名文件/目录冲突；原生选择器只在 Windows 实测后声明 |
| 高风险提醒 | 不读取或提交本机配置值；同一配置在 API、daemon、BAT 和打包内必须解析一致；成本产物不能搬到 workspace |

<a id="task-monitor"></a>

## 7. Monitor、文件事件和后台同步

必读功能规则：[监控与关闭](rules/MONITORING.md)。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 接口流程第 6.1 至 6.5 节；数据算法第 6、13 节；`docs/MONITORING_AND_LOGGING.md` |
| 首要入口 | `monitoring/daemon.py::run_monitor`、`monitoring/sync.py::MonitorSynchronizer.run_sync`、`monitoring/state.py::MonitorState`、`services/monitor_bridge.py::MonitorBridge`、`services/background_sync.py`（`state.background.run_background_diagnostics`）、`services/monitor_control.py` |
| 必须联动 | bridge API、SSE 事件、首页/设置/成本/单据刷新、Windows monitor PS1/BAT、SQLite events |
| 产物与消费者 | lock、stop flag、processed、manual overrides、monitor status、业务日志、bridge stdout/stderr |
| 最低自动化 | 完整 `tests/test_monitoring.py`、`tests/test_notifications_and_badge.py`，启动后台同步和 bridge API 测试；事件变化再跑 SSE API 与前端契约 |
| 真实验收 | daemon start/ready、启动后立即放文件、事件 1 秒合并、60 秒兜底、停止 localhost 后 monitor 仍在、stop-all 退出 |
| 高风险提醒 | PID+lock 才是运行真值；ready 必须在第二次补漏后；周期无变化不能全量解析；正式入口不能退回 FastAPI 内线程 |

<a id="task-settings"></a>

## 8. 设置、偏好、诊断与 WebUI 关闭

WS-18 从 `AppState`、`SQLiteRepository.ensure_first_opened_at`、`AboutService` 到 `App.vue` 和官网 `#sponsor`。回归 WS-14、`test_website.py`、`sponsor-modal.spec.ts` 和官网 Node 测试，走查五外观、390px、双入口单实例和切档缺图。

2026-12-03 `WS-14` 关于页升级与支持包脱敏：同时定位 `src/invoice_hub/about_documents.py`、`version.py`、`services/about.py`、`services/diagnostics.py::SupportPackageRedactor`、`SettingsAboutPanel.vue`（4 组卡片 + 离线更新日志/隐私/致谢弹窗 + 反馈 `bug`/`feature` 分流）、`FeedbackDialog.vue`（`initialKind`）及 `release/build_core.py`（`PRIVACY.md` / `NOTICE` 打包白名单）；最低增加 `tests/test_ws14_about_and_redaction.py` 与 `frontend/tests/settings.spec.ts`。

必读功能规则：[监控与关闭](rules/MONITORING.md)、[页面/单据/预览/皮肤](rules/WEB_UI.md)。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 接口流程第 3.1、6.10 节；[监控与关闭](rules/MONITORING.md) |
| 首要入口 | `services/settings.py`（settings/preferences/save_preferences）、`services/diagnostics.py`、`services/server_shutdown.py`（request/finalize shutdown）；`api/app.py::shutdown`；`page-settings.js` |
| 必须联动 | settings 模板、settings-actions CSS、common SSE、bridge、server state/PID、两个正式停止 BAT 的固定语义 |
| 产物与消费者 | preferences、support packages、server_state、server.pid、events；设置页所有分类 |
| 最低自动化 | 设置/偏好/诊断/关闭 API 测试 + `tests/test_frontend_contract.py`；涉及 bridge 再跑 monitoring |
| 真实验收 | 两种关闭选择、记住/恢复询问、停止 monitor 失败时 WebUI 保留、响应先返回后进程退出、皮肤与 no-skin 两种页面 |
| 高风险提醒 | 页面偏好不能改变两个停止 BAT；不能假设 PID 文件等于 `os.getpid()`；只在 PID 内容仍等于请求快照时删除 |

<a id="task-web"></a>

## 9. 前端页面与静态资源

2026-10-09 首页分页由 API 筛选/排序后切片，联动 list_invoices、page-index 与 read_views；最低增加 progressive loading 的首批暂停解析与 7,003 条全量统计用例，浏览器核对全选范围、迟到请求、当前资源版本与各皮肤。

必读功能规则：[页面/单据/预览/皮肤](rules/WEB_UI.md)。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 接口流程第 2 至 5、7 节；[页面/单据/预览/皮肤](rules/WEB_UI.md) |
| 首要入口 | 目标 `web/templates/*.html`、对应 `web/static/js/page-*.js`、`common.js`、`app.css`；API 消费矩阵见接口专题 |
| 必须联动 | 后端字段/错误、页面文案、空/错误/处理中状态、资源 `?v=`、所有引用同一 CSS/JS 的模板和前端契约 |
| 产物与消费者 | 浏览器 DOM、真实 table/TSV、SSE 状态、当前活动皮肤与基础无皮肤样式 |
| 最低自动化 | `tests/test_frontend_contract.py` + 相关 API 契约；JS 运行时可用时对改动文件做语法检查 |
| 真实验收 | 当前 localhost 必须实际送达新 `?v=` 与文件；桌面/390px、当前皮肤/`?no_skin=1`、关键交互、控制台和滚动链 |
| 高风险提醒 | 未保存目录草稿不能被刷新覆盖；普通禁用态不能显示等待光标；SSE 必须同时处理断线和重连；表格不能改成 div 卡片；共享桌面基础 CSS 不得因缺失大括号被包入移动端 `@media`，契约必须检查规则作用域而非只查选择器文本；详情成本区的固定高度 Grid 必须让隐式项目行按 `max-content` 排布并由外层滚动，不能把带 `overflow:hidden` 的项目卡压扁后裁掉规格表 |

共享电源、请求反馈、导航或固定栏变更还需联动 `system_controls.html`、`system-controls.js`、`_template`、settings-actions CSS 与全部普通模板。最低运行 `node --test tests/frontend_interactions.test.cjs`、前端/预览/打印静态契约和页面/关闭 API；浏览器以一个有足够滚动内容的合成目录检查 sticky、一个延迟请求检查转圈，再验证皮肤/恢复入口、取消和失败恢复。合成量仅用于 UI 行为，不构成真实大目录识别吞吐结论。

<a id="task-website"></a>

## 9.1 独立产品官网

必读功能规则：[页面/单据/预览/皮肤](rules/WEB_UI.md)、[构建与发行](rules/RELEASE.md)。

官网入口为 `website/index.html`，样式与交互为 `website/style.css`、`website/app.js`、`website/paper-scene.js`，合成演示数据由 `website/demo-data.js` 提供。先读 `website/README.md` 和 `website/ASSETS.md`，同步 FILE_MAP、README、状态和 CHANGELOG。最低检查是 `node --test website/tests/demo.test.cjs`、修改脚本语法及本地链接，视觉变化另需桌面/手机截图、真实交互和动画/减少动态效果检查。官网不请求业务 API，不加载应用皮肤，不处理真实发票；用隔离的 `wave0_ux_e2e.mjs` 检查桌面与手机页面宽度、读屏表头和表格内部滚动。

软件入口位于设置 About 模板/脚本、`services/about.py::AboutService.about`、`api/app.py` 的 `/website/` 路由及 `version.py::LOCAL_WEBSITE_PATH`；HTTP 与组包共用 `website.py` 白名单。增减官网资源须同步该白名单并检查 Core Build ID、源码快照、Windows portable、Tauri development/alpha/public-preview 与 Swift 参考壳的复制链。最低验收包括 `tests/test_website.py`、About/官网 API、设置静态契约和 build manifest 测试；localhost 实取首页、设置、官网与资源，当前皮肤和恢复入口分开记录。源码复制验收不得当作平台成品验收。

四视图和功能场景变更至少覆盖：筛选后空选择禁用、预览来源逐份保留、同票 PDF 回退与缺 PDF 整批阻断、明细税率/规格/单位分组、概念金额换算的分位守恒、五层画布进入/离开收敛与减少动态效果。Node VM 调度测试只证明控制状态，不替代真实像素或鼠标命中验收。

<a id="task-workspace-frontend"></a>

## 9.2 Vue 工作区前端

当前工作区所有业务模块均已原生 Vue 化（统一成本分析波次 2 已移除 `costs` 经典过渡 iframe），`Ink Pulse` / `Animal Island` 已在 `codex/v1.2-closure`（已合流本地 N2）中通过 `skin.css` 的零特异度 `:where(body:not([data-page="workspace"]))` 经典规则隔离、`html[data-active-skin=...]` 令牌与 `frontend/src/prototype.css` 工作区变量协调布局，`WORKSPACE_ISOLATED_SKINS` 与 `HIDDEN_BUILTIN_SKINS` 均已置空（降级与 `?no_skin=1` 恢复入口保留）。对应 HTTP / Vitest / Node 回归与五外观（默认浅色 / `website-dark` / `ink-pulse` / `animal-island` / `?no_skin=1`）浏览器实跑（`scripts/dev/cost_v2_e2e.mjs`、`wave4_native_skins_e2e.mjs`、`classic_home_e2e.mjs`）必须同时通过。

必读功能规则：[页面/单据/预览/皮肤](rules/WEB_UI.md) 的“Vue 工作区前端”。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 文件地图 15.1 节；接口流程第 2 节 `/workspace` 行；[未来工作总览](../PRODUCT_BACKLOG.md) 的 WS 条目与原型 |
| 首要入口 | `frontend/src/router.ts`、`App.vue`（模块列、缓存与 `hi.` 刷新）、`views/HomeView.vue`（标签）、`modules.ts`、`stores/modules.ts`、`components/ClassicModuleView.vue`（六模块缓存）、`components/WorkspaceSidebar.vue`、`stores/workspace.ts`（标签、置顶、宽度、比较选择）、`relations.ts`、`api/client.ts`、`stores/`；后端 `api/app.py::workspace_shell` 与 `api/workspace.py`，经典嵌入资源 `web/static/js/workspace-embed.js`、`css/workspace-embed.css` |
| 必须联动 | 后端 API 与 `frontend/src/api/types.ts`、提交构建 `web/static/app/`、THIRD_PARTY_NOTICES（新运行时依赖）、FILE_MAP 15.1 |
| 产物与消费者 | 浏览器/Tauri WebView 中的 `/workspace/*`；发布包随 `web/` 携带构建产物 |
| 最低自动化 | `cd frontend && pnpm run typecheck && pnpm test && pnpm run build`；`tests/test_workspace_frontend.py`；目录勾选预览 / 缩放 / 撤销与提示覆盖 `frontend/tests/directory-preview.spec.ts`、`preview-zoom-backdrop.spec.ts`、`toast-snackbar-tooltip.spec.ts` 与比较预览相邻回归 |
| 真实验收 | localhost 上 `/workspace` 深链接、桌面/390px（侧栏抽屉）、控制台、标签切换保留状态、侧栏拖动限位与持久化、右键比较；系统原生能力仍需真实应用窗口 |
| 高风险提醒 | 不手改 `web/static/app`；不把业务口径写进前端；依赖只用精确版本；`/workspace` 不进 OpenAPI |

WS-01 外观衔接入口为 `components/AppearanceToggle.vue`、`appearance.ts`、`styles.css` 与 `api/app.py::workspace_shell`；复用同一皮肤设置与首屏注入，不新增皮肤 API。最低增加 `frontend/tests/appearance.spec.ts` 的 CSS 失败 / 超时、保存失联 / 身份不符、重复点击、卸载迟到与恢复只读，以及 App 草稿保留 / 深链接导航和工作区 HTTP 首屏 / 恢复契约；浏览器覆盖 1280 / 390、两款皮肤、`no_skin`、勾选与原票面原色，桌面长列表另核对模块列 / 侧栏 sticky 位置。

WS-01 六模块与临时识别最低增加 `frontend/tests/modules.spec.ts`、`temporary.spec.ts`、`node --test tests/workspace_embed.test.cjs`：frame 来源 / token、隐藏导航拒绝、SSE 暂停 / 恢复、皮肤迟到、加载失败、独立缓存 / 当前刷新、批量入库路由交接、运行与展示历史双重来源复核及复制。临时识别还执行下方专用任务行。浏览器真实加载六模块并核对草稿与滚动，不能只靠 iframe 的模拟 window 宣称已加载。

<a id="task-documents"></a>

## 10. 入库单与出库单

2026-10-09 单据加载性能同时定位 `document_index.py::InboundDetails/build_index/ensure` 与 `DocumentService.document_state/document_*_preview/*_export_status`（`services/documents.py`）；最低增加 `test_document_index.py`、`test_progressive_loading.py` 的无需无关扫描、部分候选只读、缓存失效及停止/恢复用例。首页批量可优先准备勾选票，但不能放宽正式导出的身份复核。

必读功能规则：[页面/单据/预览/皮肤](rules/WEB_UI.md)、[成本](rules/COST_ANALYSIS.md)。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 接口流程第 3.4、6.8 节；数据算法第 10、12.3 节 |
| 首要入口 | `projections/documents.py::build_inbound_preview/build_outbound_preview/write_*_workbook/rmb_uppercase/_ensure_detail_rows`；`services/documents.py::DocumentService` 的 `_inbound/_outbound_document_target` 和导出方法 |
| 必须联动 | 两个 Excel 模板、documents API、page-documents、首页 page-index 勾选交接、设置页单据目录/默认值、平台打开文件 |
| 产物与消费者 | `watch_dir/入库单/*.xlsx`、`outbound_invoice_dir/出库单/*.xlsx`；预览与导出状态 |
| 最低自动化 | 完整 `tests/test_documents.py` + 单据/源预览/打印前端契约与 `node --test tests/frontend_interactions.test.cjs`；批量需身份、缺明细、同票副本、停止/未知结果检查；路径配置变化再跑 paths/API |
| 真实验收 | 5 行与超模板行数、合并单元格/格式、覆盖/副本/取消/打开、文件占用、删除后重导、实际 Excel/WPS 打开 |
| 高风险提醒 | 单据不进入 monitor 自动生成；入库逐明细不合并；服务端只接受计算出的受控根内路径 |

<a id="task-preview"></a>

## 10.1 发票预览与批量打印

必读功能规则：[页面/单据/预览/皮肤](rules/WEB_UI.md)。

OFD 专用入口为 `services/ofd_rendering.py`（含共享 `verify_ofd_component` 与开发模式 `INVOICE_HUB_DEV_OFD_COMPONENT`）、`tools/ofd-preview/`、`scripts/dev/build_ofd_preview.py` 及双平台 Tauri 组包/验包门禁，必须联动核心源码指纹、依赖/JDK 锁和 [OFD 预览说明](../OFD_PREVIEW.md)。最低检查 `tests/test_ofd_rendering.py`、`tests/test_tauri_dev_app.py`、`tests/test_tauri_windows_portable.py`、`tests/test_macos_release_contract.py` 与 `tests/test_server_sources.py`，并以 `INVOICE_HUB_TEST_OFD_COMPONENT` 显式指向本平台构建组件运行真实 Java/PNG（含本地混选与挂载共享来源）回归；没有组件时的 skip 不能写成引擎通过。相邻 PDF/XML/图片、续租、源变化、打印和前端错误/系统打开契约继续执行。组件校验变化还需覆盖缓存命中无重复哈希与变更失效、发布模式忽略开发变量与缺/篡改组件阻断；预检查变化需覆盖模板图层和补充平面文字失败保护。依赖裁剪比较相同样本的完整与精简 PNG，发布仍需双平台 runtime/成品与许可验收。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 数据算法第 12.5 节；接口流程第 2、3.2、6.12 节；AGENTS 全局路径边界；[页面/单据/预览/皮肤](rules/WEB_UI.md)、[macOS 参考壳](rules/MACOS.md)、[Tauri 宿主](rules/TAURI_HOST.md) |
| 首要入口 | `services/file_preview.py`、`services/invoice_printing.py`、`services/document_rendering.py`、`services/preview_print.py::InvoicePreviewPrintService.prepare_invoice_preview/keep_invoice_preview_alive/prepare_invoice_print`、`page-index.js`、`invoice_print.html` |
| 必须联动 | API 路由/错误、预览闲置续租与 `404/410` 恢复、首页 DOM/CSS/静态版本、build manifest capabilities、Swift required routes 和 popup policy、OpenAPI verify、接口/数据/平台文档 |
| 产物与消费者 | 短期内存 job、分页 PNG/XML 文本、受控打印 HTML、macOS 系统打印面板；不产生 SQLite 或投影主数据 |
| 最低自动化 | `test_file_preview.py`、`test_invoice_printing.py`、两份预览/打印前端契约、`test_api_contract.py`、`test_build_manifest.py`、`swift test` |
| 真实验收 | 预览分页/缩放/打开文件和位置；弹窗超过原 15 分钟截止时间后仍可用；后台/恢复前台、后端重启和 job 回收后自动回到原文件/页码；批量打印同票收敛、首次打开非空、横纵混排，并核对 A4 与打印机保留 A5/default margins 时“源页数 = 打印纸数”；真实 WKWebView 系统面板及取消，不实际出纸 |
| 高风险提醒 | preview 不得按同票收敛；续租只能滑动延长闲置期限，弹窗关闭必须停止，不得绕过目录/源文件/缓存边界；print 不得接受任意路径或非 PDF；popup 只能 exact about:blank -> 同端口 print job，不能带通用 bridge；首印必须等待 `load + decode` 和两次渲染帧，不能固定 A4、使用打印态 `100vw/100vh` 或在末页后强制分页 |

<a id="task-bookkeeping"></a>

## 10.2 业务资料夹与做账 W8/W9

必读功能规则：[做账](rules/BOOKKEEPING.md)。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 接口流程第 3.5 节；数据算法第 3.2、4.5 节；[做账](rules/BOOKKEEPING.md) |
| 首要入口 | 业务资料夹 `services/dossier.py::BusinessDossierService.business_dossier/_scan_business_dossier`；做账用例 `services/bookkeeping.py::BookkeepingService`；`bookkeeping/repository.py`、`validator.py`、`vouchers.py`、`decisions.py`、`catalogs.py`、`mapping.py`、`batches.py`；首页资料夹容错在 `page-index.js`，做账页在 `page-bookkeeping.js` |
| 必须联动 | 公司资料夹受控路径、profile/catalog/mapping/store 绑定、proposal revision、统一 validator、batch manifest/XLSX、API/页面 blockers、runner facts |
| 产物与消费者 | 公司资料夹 `凭证/` 下 JSON、批次、日志；`/api/v1/business-dossier*`、`/api/v1/bookkeeping/*` 和做账页 |
| 最低自动化 | 资料夹变化至少运行 `tests/test_api_contract.py` 的资料夹/线程池/有界扫描用例与 `tests/test_frontend_contract.py` 的资料夹刷新容错契约；做账变化运行全部 `tests/test_bookkeeping_*.py`、`test_api_bookkeeping.py`、`test_runner_dryrun.py` |
| 真实验收 | W9 profile/科目/辅助/映射人审必须基于目标账套重新采集；真实 Safari apply、读回和 reconcile-only 属 W10，每次 apply 仍需当回合明确授权 |
| 高风险提醒 | 资料夹导航不得变成完整发票扫描或任意本机打开器；截断统计和 `os.scandir` 迭代中断后的累计统计都必须显式标为下界且不能阻塞发票列表。做账不得自动迁移、不绕过 blockers、不猜最新 XLSX、不直接写状态 JSON；测试通过不授权真实账套迁移、审批、导出或导入 |

<a id="task-bank"></a>

## 10.3 银行流水底稿与凭证草稿

银行逐笔流水跨期核对从 `bank/checks.py::check_continuity`、`services/company_bank_transactions.py` 到 `BankAccountSummary.vue`。追加运行 `tests/test_company_bank_transactions.py`，检查整份快照、账户、月份、筛选合计和异常来源。

网银版式从 `bank/pdf_layout.py`、`layouts.py`、`company_bank_layouts.py`、`BankLayouts.vue` 进入，联动识别缓存、底稿、回单匹配、月度核对、凭证引用与 L0 bank 工具。额外运行 `test_bank_pdf`、`test_workspace_p2`、`test_workspace_p3`、`test_company_bank`、`test_company_receipts`、`test_company_month_review`、网关专项、全量前端与 `workspace_p3_e2e.mjs`。核对多页方向、独立余额与笔数冲突、非整月、回单双向唯一、试算禁存、同版式复用与窄屏。

必读功能规则：[做账](rules/BOOKKEEPING.md)（“银行流水底稿规则”一节）。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 数据算法第 4.6 节；接口流程第 3.5.1 节；[做账](rules/BOOKKEEPING.md) |
| 首要入口 | `bank/workpaper.py::run/discover/analyze/build_tables`；适配器 `bank/boc.py`；校验 `checks.py`；匹配 `matching.py`；分类 `classify.py::suggest`；脱敏 `redaction.py::RedactedView/scan`；命令行 `bank/__main__.py`；凭证草稿 `vouchers.py::build_drafts/_input_policy`、科目定位 `ledger.py::Ledger.find`、审核与导出 `jierui.py::write_review_xlsx/export`、命令行 `voucher_cli.py` |
| 必须联动 | 标准记录字段（models）与全部适配器；分类文案不含户名的约束与脱敏视图；底稿表头与 `WORKPAPER_SCHEMA`；`往来单位.json` 合并语义 |
| 产物与消费者 | 输出目录（默认公司资料夹 `银行流水整理/`）下私有 JSON/XLSX、`往来单位.json`、`.脱敏密钥`、`脱敏对照表.json`；`脱敏/` 下脱敏 JSON/XLSX 与脱敏报告；消费者是会计人员和外部 AI 辅助 |
| 最低自动化 | `tests/test_bank_workpaper.py`、`tests/test_bank_vouchers.py`；改动脱敏或分类时还需检查泄漏扫描与 fail-closed 用例，改动导出时检查整月拦截与重复导出保护；改动审核表读取或 `validate` 时同跑 `tests/test_company_vouchers.py`（页面凭证草稿复用它们） |
| 真实验收 | 用户本机真实对账单/回单运行一次，核对校验结果、回单匹配率与脱敏底稿；真实产物留在公司资料夹，不进仓库 |
| 高风险提醒 | 不把建议分录写入 `凭证/` 或导入账套；不按文件名猜版式；不放宽泄漏扫描；不把密钥/对照表放进脱敏目录；不在测试中使用真实资料 |

<a id="task-companies"></a>

## 10.4 公司清单（WS-07）

抵扣导出表漏行或属期未知时，从 `company_deduction.py::parse_deduction_workbook` 核对实际行列，再查 `source_move.py::period_folder_check`。同时跑 `test_company_deduction.py` 和 `test_source_move.py`，区分范围错误、真实空表与缺列。

WS-02 目录保护另读 `services/company_directory_guard.py`，最低增加 `tests/test_company_directory_guards.py`（同名替换、根 / 前缀链接、junction、文件父路径、共享上级与嵌套清单损坏）；`test_company_setup.py` 同时覆盖任务 binding / 签名损坏和登记前目录替换。只读发现不写目录；POSIX 句柄创建与 Windows / 网络盘真实语义分别验收。

已有资料夹[登记预览](INTERFACES_AND_FLOWS.md#folder-preview)从 `CompanyCreateForm`、`SourceCoverage` 和 `CompanySettings` 进入。核对 `company_detection`、`company_registry`、`company_folders`、`dossier` 的候选边界与 `company_deduction.statistics_period`。在下表基础上增加 `test_company_month_review.py`、`wave4_native_skins_e2e.mjs` 与 `month_review_e2e.mjs`。覆盖内部目录、已有映射、无属期空表与零笔、换公司迟到响应和窄屏勾选。

[资料放置与票面引导](INTERFACES_AND_FLOWS.md#folder-guide)从 `FolderGuide`、`LedgerGuide`、`CompanyDirectories`、`CompanyOverview`、`CompanyLedger` 与 `format.ts` 进入。联动 `App.vue` 登记反馈、`relations.ts` 只读绑定与 `company_refresh` 默认范围。加测 `company-setup.spec.ts`、`companies.spec.ts`、`test_source_bindings.py`、`wave4_native_skins_e2e.mjs` 与 `month_review_e2e.mjs`。区分路径存在、尚无汇总、零张、旧汇总、单侧待核和实际校验失败。

必读功能规则：[做账（公司清单）](rules/BOOKKEEPING.md#company-registry)、[监控与关闭](rules/MONITORING.md)、[页面/API](rules/WEB_UI.md)；方案与后续步骤见[未来工作总览 WS-07](../PRODUCT_BACKLOG.md#ws-07)。

WS-03 / WS-04 另定位 `company_views.py::active_project_fields`、`company_projects.py::project_fields`、`company_compare_details.py`、`company_receipts.py`、`CompareGallery.vue`、`CompareThumbnail.vue` 与共享 `api/preview.ts`。最低增加 `tests/test_company_receipts.py`、项目 / 往来集成回归、`frontend/tests/compare-gallery.spec.ts`、静态首页契约及 Node 交互；接口与算法地图同日条目定义能力边界。银行 / 抵扣缓存签名修改需两者相邻回归。非监控发票仍不可预览。

WS-01—07 核对先看[当前实现与开发余项](../../IMPLEMENTATION_STATUS.md)，再按[三轮真实验收清单](../MIGRATION_GAP_CHECKLIST.md#ws-real-acceptance)执行；历史测试记录不替代当前版本实测，待开发能力不按已实现范围验收。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 接口流程第 3.5.3 节；数据算法第 4.8、9.3 节 |
| 首要入口 | `services/company_registry.py::CompanyRegistryService`（`pick_directory`、`setup::CompanySetupService`（`company_setup.py`）、`folders::CompanyFolderService`（`company_folders.py`），`_load/_save/_check_revision`、`_clean_root/_clean_subdirs`、`_plan/create_subdirs`、`_after_write`）、`detect_subdirs`；`services/company_views.py::CompanyViewService`、`directory_freshness`、`company_ledger`；`services/company_ledger.py::build_invoice_ledger`；`services/company_bank.py::BankFlowReader/build_bank_ledger`（银行流水，复用 `bank/workpaper.discover` 与 `bank/checks.py`）；`company_views.py::compare` 与 `COMPARE_RELATIONS`、`services/company_deduction.py::build_deduction_check`（抵扣核对）；`services/company_settlement.py::build_settlement_check`（往来核对）；`company_views.py::same_number` 与 `services/company_same_number.py::build_same_number_check`（同号检查，可跨公司）；`services/company_projects.py::build_project_summary/ProjectAssignmentStore`（项目汇总与人工归属）；`services/invoice_tags.py::InvoiceTagStore`（发票标签）；`services/company_vouchers.py::read_draft/save_draft`（凭证草稿审核表读写，复用 `bank/jierui.read_review_xlsx/validate`）；`services/company_inventory.py::build_inventory_check`（进销存，复用 `bank/vouchers.cost_of_sales` 与 `projections/costs.py::read_only_inputs`）；`targets/companies.py::company_taxpayer_for/taxpayer_type_for/company_for_dir`；路由 `api/routes/companies.py`、`api/routes/company_folders.py`；AppState 只负责构造 `state.companies`、`state.company_views` |
| 必须联动 | 子目录提示词与 `services/dossier.py::BUSINESS_DOSSIER_DIR_HINTS` 共用；路径保存规则 `targets/paths.py::serialize_config_path`；接线测试 `SERVICES`；纳税人类型经 `company_taxpayer` 进入全部成本计价入口（见第 5 节）；只读列表行结构跟随 `InvoiceListService`；自定义目录功能分发联动 `company_refresh.py`、`source_move.py`、`company_bank_layouts.py` 与 `frontend/src/relations.ts` |
| 产物与消费者 | `runtime/local_state/companies.json`、`runtime/local_state/company-setups/`；公司资料夹根目录 `项目归属.json`、`发票标签.json`（用户保存时写）；只读消费公司资料夹 `做账草稿/账套读回/序时账_*.txt` 与最新 `科目表_*.json` 快照（无快照时 `凭证/科目表.json`）（进销存期初、科目编码与非库存判断）；`runtime/local_state/invoice_tags.json`；`/api/v1/companies*`（含 `/folders/*`）；`/workspace/` 首页（`frontend/src/views/HomeView.vue`、`components/WorkspaceSidebar.vue`、`CompanyPanel.vue`、`DirectoryPanel.vue` 与 `components/Company*.vue`、`stores/companies.ts`、`stores/workspace.ts`） |
| 最低自动化 | 前端改动另跑 `frontend` 的 typecheck/test/build 与 `tests/test_workspace_frontend.py`；`tests/test_api_companies.py`、`tests/test_company_folders.py`、`tests/test_company_crud_and_search.py`、`tests/test_workspace_search_and_files.py`、`tests/test_company_setup.py`、`tests/test_tauri_host_rpc.py`、前端 `company-setup.spec.ts` / `company-folders.spec.ts` / `workspace-crud-search.spec.ts` / `workspace-phase2.spec.ts` 与 Rust company picker payload / lifecycle 契约、`tests/test_company_views.py`、`tests/test_company_ledger.py`、`tests/test_company_bank.py`、`tests/test_company_deduction.py`、`tests/test_company_inventory.py`、`tests/test_company_settlement.py`、`tests/test_company_same_number.py`、`tests/test_source_move.py`、`tests/test_company_payroll.py`、`tests/test_export_profiles.py`、`tests/test_company_projects.py`、`tests/test_invoice_tags.py`、`tests/test_company_vouchers.py`、`tests/test_company_voucher_generate.py`、`tests/test_appstate_service_wiring.py`、`tests/test_development_documentation.py`；纳税人类型相关再跑 `tests/test_summary_and_costs.py` |
| 真实验收 | 包外中文/空格路径、网络盘、Windows 盘符与大小写不敏感卷上的重复/嵌套判断；公司原生目录选择的 desktop / browser 选择 / 取消 / 超时另测；新建与映射在合成父目录验证计划 / 确认 / 失联查询 / 只建空目录，公司级原生回收站删除与硬盘改名手改迁移另在真机验收，双平台成品与真实资料另验 |
| 高风险提醒 | 清单不是第二个 watch_dir：不得启动第二个监控、不得对非活动公司后台扫描或写投影；损坏文件不能当空清单覆盖；补建只能新建空目录；`DELETE /api/v1/companies/{id}` 仅删条目，移入系统回收站必须走 `/trash-preview` + `plan_hash` + `confirm: true` 原生回收站（绝不永久删除、不触碰外部导入文件夹） |

<a id="task-skins"></a>

## 11. 皮肤系统

[WS-15](../PRODUCT_BACKLOG.md#ws-15) 在两款 `skin.css` 的工作区分区维护。同步 `skin.json`、`BUILTIN_SKINS` 与 API 和静态契约。运行 `wave4_native_skins_e2e.mjs` 核对起始页、切换、恢复及 CSS 字节，运行 `cost_v2_e2e.mjs` 核对可见标题、提示、指标、控件及弹窗，运行 `classic_home_e2e.mjs` 核对经典页。三组均须覆盖五种外观和桌面、390px。

2026-12-15/16 在 `codex/v1.2-closure`（已合流本地 N2，后续 `WS-15` 工作区蒙版与立绘氛围重设计亦已合流 N2）按 [BUG-09](../PRODUCT_BACKLOG.md#bug-09) 完成两款装饰皮肤修复并清空 `HIDDEN_BUILTIN_SKINS`：两份 `skin.css` 经典裸元素与 `.shell` 统一改为 `:where(body:not([data-page="workspace"]))` 零特异度隔离并移除高特异度按钮覆写，`animal-island` 的 `--ws-accent-ink` 与 `--ws-primary-ink` 均设为 `#10111a`（≥4.5:1），经典首页 `.watch-dir-history__label` 调为 `#5a3b24`。五外观（默认浅色、`website-dark`、`ink-pulse`、`animal-island`、`?no_skin=1`）须跑通 `cost_v2_e2e.mjs`、`wave4_native_skins_e2e.mjs` 与 `classic_home_e2e.mjs` 并经视觉 QA 复核。图标另读[宿主规则](rules/TAURI_HOST.md)，联动 `AppIconState`、通知 store、SSE 和工作区首屏，增加 `test_notifications_and_badge.py`、Rust 回滚与缩放、双标签页未读换图回归。

必读功能规则：[页面/单据/预览/皮肤](rules/WEB_UI.md)。

新共享控件适配需检查原有两款皮肤的 `.appearance-toggle/.system-power` 稳定尺寸、全页关闭弹窗、批量单据和窄屏布局；Ink Pulse 保留深色单据预览，实际 PDF/图片源票面不反色。更新 `skin.json`、`BUILTIN_SKINS` 与前端/API 契约；实际 HTML 动态 CSS `?v=` 和字节必须匹配。

默认 White/Dark 任务同时检查 `appearance_toggle.html`、`appearance.js`、`common.js` 的 skin 同步通知、设置/皮肤列表及 `website-dark`；最低覆盖 CSS 加载失败/保存失败/双击/草稿保留、首屏注入、恢复入口与 reduced-motion。桌面品牌图标从 `scripts/dev/generate_desktop_icon.py`、`src-tauri/icons/`、`tauri.conf.json` 定位，运行 `tests/test_desktop_icon.py` 和 Tauri scaffold 契约，并目视多尺寸；原生任务栏/Dock/托盘和新包需要另行平台验收。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 接口流程第 3.6、6.9 节；数据算法第 12.2 节；[页面/单据/预览/皮肤](rules/WEB_UI.md) |
| 首要入口 | `services/skins.py::validate_skin_zip/SkinService`、`api/app.py::_skin_zip_body/active_skin_link`、page-skins、common 首屏水合 |
| 必须联动 | 内置 `skin.json/skin.css/asset-sources.json`、字体/纹理、设置外观分类、所有普通模板和 no-skin 恢复 |
| 产物与消费者 | `runtime/local_state/skins`、服务端 CSS/资产响应、普通页面样式 |
| 最低自动化 | 皮肤相关 `tests/test_api_contract.py` + `tests/test_frontend_contract.py` + `tests/test_paths.py` 的存储隔离 |
| 真实验收 | 导入/替换/启用/重置、恶意 ZIP 拒绝、当前皮肤与 no-skin、桌面/移动关键业务表格不被破坏 |
| 高风险提醒 | 禁止 JS/HTML/脚本/远程资源；先全量校验再写盘；导入目录不能是 watch_dir；内置同 id 不能被覆盖 |

<a id="task-windows"></a>

## 12. Windows 正式入口与平台交互

必读功能规则：[Windows](rules/WINDOWS.md)、[监控与关闭](rules/MONITORING.md)。

Windows 环境加固还需用真实 Winsock abortive close 验证完整 200/204 不等 EOF、截断仍保留 10054；随包 Python 与新 EXE 验证错误 PYTHONHOME 不再污染标准库，spawn 失败不得残留旧握手成功日志，OS 错误只输出代码。对应入口为 BackendHost::launch 与 local_http 的 Windows 回归。

启动探测/浏览器兜底定位 `local_http.rs`、`backend.rs`、`startup_diagnostics.rs` 与 `main.rs`。最低执行 `cargo test --locked --tests` 的 framing、lifecycle、ownership/updater 相邻测试及 `test_tauri_lifecycle_contract.py/test_tauri_host_rpc.py/test_development_documentation.py`。传输须覆盖完整后 reset、204、分片/chunked、连接不关闭、截断、超限、重复 proof、总超时和错误脱敏，并覆盖 `>128 KiB` `/openapi.json` 握手通过、超 1 MiB 拒绝、非 OpenAPI 探针维持 128 KiB 上限及实测 FastAPI 端点体积跨层契约；surface 须覆盖成功不询问、接受/拒绝、等待时身份失效和浏览器失败。Windows 真机/成品/BAT/原生弹窗与真实浏览器另行验收，合成测试不得替代。

启动诊断任务联动 `api/main.py::check_startup_port`、根 `检查启动环境.bat`、Windows 模块和 `run_start_localhost.ps1`、Tauri `startup_diagnostics.rs/main.rs`。最低验证真实监听 PID、未知/其他环境占用保持存活、无 Python/坏配置仍可诊断、PS7/PS5.1、GUI 原生提示、跨目录单实例、同实例唤回、PE 产品描述和当前成品；不得把插件无法截图计为视觉验收通过。

源码 venv 握手修改定位 `Test-IHProcessIdentity`，最低增加 PS7/PS5.1 的 venv/base 分离身份正向与未知 Python、错误模块/root/config 负向回归，并复验启动复用和 PID 停止两个消费者。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 接口流程第 6.1、6.10 节；[Windows](rules/WINDOWS.md)；`docs/MAC_WINDOWS_WORKFLOW.md` |
| 首要入口 | 根四个 BAT、`scripts/windows/InvoiceHub.Windows.psm1`、启动/停止/monitor/设置迁移 PS1、`platform/windows.py`、`native_dialogs.py` |
| 必须联动 | config/targets 路径、API 入口、package/build/runtime manifest、server PID/state/log、MonitorBridge、浏览器派发、Windows 锁和 portable 验包 |
| 产物与消费者 | 用户双击入口、`.lnk`、localhost/monitor 进程、runtime 诊断文件、系统壳/选择器 |
| 最低自动化 | paths/monitoring/API/release/update/settings-migration/Windows contract 与 `compileall`；PowerShell parser、UTF-8 BOM、固定路径/PATH PS7 选择、强制 PS5.1 和无 charset UTF-8 health 中文路径动态回归 |
| 真实验收 | 正式根 BAT 启动、首页与 health、连续/并发启动、stale state、外部占端口、只停 WebUI、stop-all、根快捷方式、浏览器拉起、原生选择器 |
| 高风险提醒 | 含非 ASCII 且可能由 PS 5.1 执行的发布 PS1 必须 UTF-8 BOM；固定 Program Files 路径不存在不代表没有 PS7，必须继续解析 PATH/App Execution Alias；PS5.1 不得直接信任无 charset JSON 的 `.Content`，必须按原始 UTF-8 字节解码后继续严格身份检查；自动化 Python 测试不能替代成品 BAT；系统壳派发成功后不要重复开 URL |

<a id="task-macos"></a>

## 12.1 macOS 壳、构建握手与原生桥接

必读功能规则：[macOS 参考壳](rules/MACOS.md)、[监控与关闭](rules/MONITORING.md)。

Windows Tauri 双启动任务定位 `main.rs`、`backend.rs::spawn_backend_liveness_watcher` 和 preferences API；至少验证两种启动偏好、页面关闭后 host/backend/端口释放、单实例及监控保留/停止。ZIP 入口为 `scripts/dev/tauri_windows_portable.py`，构建读取本次工作区的干净快照，不能把旧候选 receipt 当作最新代码验收。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | [平台架构](PLATFORM_ARCHITECTURE.md)第 5 至 8 节；接口流程第 3.2、6.12 节；[macOS 参考壳](rules/MACOS.md) |
| 首要入口 | `BackendPaths.swift`、`LocalBackendController.swift`、`BuildHandshake.swift`、`InvoiceHubSparkleUpdater.swift`、`StartupSurface.swift`、`WebView.swift`、`InvoiceHubAPIClient.swift`、`InvoiceHubMacApp.swift`、`src-tauri/src/main.rs`、`src-tauri/src/backend.rs`、`src-tauri/src/monitor_recovery.rs`、`src-tauri/src/monitor_recovery/windows_marker_store.rs`、`src-tauri/src/monitor_bridge.rs`、`src-tauri/src/update_coordinator.rs`、`scripts/dev/tauri_dev_app.py`、`scripts/dev/tauri_recovery_smoke.py`、`scripts/dev/tauri_public_preview_smoke.py`、开发与正式三个 release 脚本 |
| 必须联动 | Python build/package/runtime manifest/health、OpenAPI 路由、API/做账协议/capabilities、固定端口、Application Support、owned/external、启动方式、升级标记与 monitor 恢复、原生面板和打印 identity；Tauri updater 还要联动 backend 私有 secret、Host RPC runtime gate/candidate、authenticated bridge、platform marker store、coordinator、Windows `on_before_exit`、macOS relaunch 与 ExitRequested；Swift/Sparkle 仅保留参考实现 |
| 产物与消费者 | ordinary development schema-3 arm64 `.app`（本地 ignored、updater-disabled）；L10-E development recovery-smoke `.app`（本地 ignored、不可安装）；正式 arm64 `.app/DMG/Sparkle ZIP`；三类 manifest/SBOM；Application Support 配置/runtime/PID/log；WKWebView 页面 |
| 最低自动化 | Swift recovery contracts 继续覆盖参考壳 marker/gate。Tauri setup/updater 改动至少跑锁定 Rust format/check、Host RPC deferred-commit 单测、authenticated bridge、update coordinator、monitor recovery、Windows marker/source contracts，以及 Python valid/tampered/replayed/non-empty HMAC、empty install body/redaction 和 lifecycle/doc contracts；必须锁定 startup restore 晚于 gate/manage、disabled runtime inert、response flush 早于 commit、writer/latch loss 无副作用、并发操作/普通 Quit 拒绝与 relaunch prepared。L10-E 还必须覆盖 ordinary/recovery staging 可重复性、精确 endpoint/key/字段拒绝、临时路径、关闭自动检查、marker scope、health/monitor 身份和 runner 三条 HTTP allowlist。public-preview 还必须锁定 pending receipt 默认拒绝、仅内部首轮允许、finalized output 与 DMG SHA-256 精确绑定、DMG/receipt 复核、quarantine、没有 development state override、`open -n -W -g` 启动和 shutdown 后 SSE 结束；Windows public-preview 还必须锁定 WebView2 hash、单次 marker、两层 Authenticode、包内 EXE 哈希与安装器/SHA-256/receipt 三项 Actions artifact。它们不替代真实 Feed/update；完整 Windows Tauri target check 仍受 `ring`/`assert.h` 环境限制。其余 build/release/Mac/API/前端门禁按修改面运行，制品模式仍必须互斥 |
| 真实验收 | L9/P1-Q 已覆盖 ordinary development app 的 fixed-port owned backend、health/background、首页/静态资源、desktop 默认，以及真实 Cmd-Q 的 shutdown POST、stopped state、child/PID/端口清理；SSE 未及时退出时命中显式 kill+wait。L10-E 已以一次临时 HOME/state/watch 的 authenticated startup restore 观察到 monitor `running && ready`、marker 删除、显式 stop、本次进程组/PID/固定端口/临时目录清理和 `update_requests=0`。public-preview runner 已对本轮成品执行，但隔离 HOME 身份检查未通过；实际默认配置的 ready、页面和 monitor 启停已另行复核；该样本必须由 mounted-DMG 复制、隔离 HOME、真实 quarantine 和 LaunchServices 启动，不得直接运行 Mach-O 或清除属性。外部终止仍不作可拦截承诺；仍需 owned/external、browser、NSOpenPanel、tray 点击/单实例、预览/打印、真实 Feed/合法与篡改下载、安装/重启、签名/notary/staple、quarantine、首次目录授权、正式旧版到新版且 monitor 恢复 |
| 高风险提醒 | 不只凭 health.ok 连接；正式 core 无效不得回退 checkout；握手和 recovery 请求都必须有界并重验 generation/phase/PID。Updater activation 晚于 gate release 与 app manage；startup restore 失败保留 marker 和诊断界面。普通 development/internal-alpha 必须 updater-disabled；L10-E development 只接受固定不可达 endpoint、无验签能力 key sentinel 和精确三字段 updater 对象，runner 不得调用 check/install 或 bridge start。完整候选只在 host 内，Web 不接收/返回 URL、signature 或 artifact ID；成功响应必须 flush 后才放行 private commit，writer/spawn/latch loss固定 `CommitLost` 且无副作用。Windows installer callback 必须确认 backend 终止，macOS 必须先停 backend/prepare relaunch 再 restart；外部不得获得安装 bridge。不换端口、杀未知进程或以 smoke 冒充真实升级证据 |

<a id="task-tauri"></a>

## 13. 公开基线与新平台构建

必读功能规则：[Tauri 宿主](rules/TAURI_HOST.md)、[构建与发行](rules/RELEASE.md)。

升级与回退先看[三轮待验项](../release/RELEASE_READINESS.md#open-22)。运行 `python -B scripts/dev/rehearse_upgrade.py`、`tests/test_settings_migration.py` 和 `tests/test_release_workspace.py`，分别核对同用户桌面状态复用与独立 core 白名单导入。真实平台另验。

新版发版从[准备清单](../release/RELEASE_READINESS.md)进入。升版先在副本运行 `tauri_version_sync.py --check` 与 `tests/test_tauri_foundation.py`，再核对平台契约、锁、前端重建与第三方声明。运行 `tests/test_release.py::test_current_core_inputs_pass_release_scan` 检查当次前端与真实组包输入。隐私说明同时核对离线 API、`tests/test_ws14_about_and_redaction.py` 与官网。

Windows portable 目录发布重试需覆盖短暂 5/32/33 成功、持续失败达到上限和无关错误立即失败；不得把目录拒绝当作验包通过，测试入口为 test_stage_publish_retries_only_bounded_windows_sharing_errors。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 历史净化执行记录；[Tauri 宿主](rules/TAURI_HOST.md)、[构建与发行](rules/RELEASE.md)；接口流程第 6.11 至 6.13 节 |
| 首要入口 | `version.py`、`release/*`、`HISTORY_SANITIZATION_EXECUTION.md`、`.github` 治理配置；当前 `v0.3` 使用 `scripts/dev/tauri_version_sync.py`、`tauri_doctor.py`、`tauri_bootstrap.py`、`src-tauri/src/backend.rs`、`src-tauri/src/monitor_recovery.rs` 和 `src-tauri/src/host_rpc.rs` |
| 必须联动 | LICENSE/NOTICE/贡献与安全文档、README/状态/架构地图、依赖锁、公开仓库设置、Release 元数据；Tauri lifecycle/updater 改动再联动 `api/app.py` 的 install body/error/origin、`services/about.py` 的 metadata approval、`platform/host_rpc.py`、monitor 子进程环境、Web consumers 与 Host RPC contracts |
| 产物与消费者 | 新的 `v0.3` 才产生 NSIS、DMG/更新归档、Feed、源码归档、SBOM 和发布收据 |
| 最低自动化 | 公开基线运行文档/许可证、候选内容和 all-ref secret/业务数据扫描；foundation 先跑版本同步、doctor fail-closed 与 pnpm lock 测试；lifecycle/updater 变更再跑 isolated Rust HMAC/identity/OpenAPI/post-preference revalidation/RPC revocation、manifest hash、candidate 主动 TTL/order、`.app/Contents` sibling state-root rejection、macOS custom menu/Cmd-Q 共用 `app.exit(0)` 且拒绝 predefined Quit、L10-R lifecycle lease/ready-only/pending-marker/Unix-symlink contract，以及 Python host-RPC direct no-proxy transport、hosted strict `Cache-Control: no-cache` fresh-200/cache-ETag-304 rejection、host-check immediate-busy/approval-retention、non-host check bypass、install-lock immediate-error/approval-retention/no-second-RPC、empty-install-body/redacted-error TestClient contracts，每个 RC 最多一次完整回归 |
| 真实验收 | `v0.3` 每平台最终 RC 一次安装、启动、目录选择、托盘与更新烟测，失败后仅重跑受影响类别 |
| 高风险提醒 | 退休预公开包、receipt 和 Tag 不得重打、复用或上传。历史净化不授权 Release/Feed。Tauri 不重写业务核心，未知 `127.0.0.1:8766` 占用必须失败。Host proof 与 monitor recovery proof 都只使用 backend-private secret + fresh HMAC，但 secret 绝不可发给候选端口或暴露网页/API/日志；普通 bridge 与 authenticated recovery 不得混淆。strict Feed approval、300 秒候选、两阶段 response-then-private-commit、verified download -> pause -> install -> relaunch、CommitLost、startup restore 和平台退出顺序都必须保持。当前源码 coordinator 已接线，但普通 development/internal-alpha updater-disabled；L10-E 的不可安装恢复样本不能替代真实 Feed、合法/篡改更新、安装和 restart 的独立授权与平台验收。 |

归档身份补充：必须以 `text=auto` 把自动识别的普通文本固定 LF，不能用 `* text` 把二进制强制归类为文本；Windows 组装的 Git archive 必须显式禁用 `core.autocrlf`。最低自动化门禁同时要求 `autocrlf=true` 全新 checkout 无 tracked changes、二进制 blob/checkout/archive 字节一致，以及 true/false 两种 Git 配置实际导出后的 Core Build ID 相同；创建隔离 Git checkout 的动态契约还必须在普通源仓库和 `--depth 1 --no-local` 浅源仓库中都通过。

<a id="task-release"></a>

## 13.1 About、更新 Feed 与平台安装

必读功能规则：[构建与发行](rules/RELEASE.md)、[Tauri 宿主](rules/TAURI_HOST.md)。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 发行计划、接口流程第 3.1/6.13 节；`docs/release/UPDATE_SYSTEM.md` |
| 首要入口 | `services/update_service.py`、`services/about.py::AboutService.check_for_updates/install_update`、`release/update_metadata.py`、`version.py`、`platform/host_rpc.py`、设置 About 模板/JS/CSS；`v0.3` 增加 Tauri updater 与 Host RPC adapter |
| 必须联动 | package identity、preferences、启动后台 timer、事件、Feed、update install API 的 `{}` body/error、manifest hash、monitor lifecycle 和 Host RPC authorization |
| 产物与消费者 | `v0.3` 生成 GitHub Pages Feed、签名更新资产和 Tauri 安装器 |
| 最低自动化 | 覆盖 fresh Feed approval 与 cache/ETag/`304` rejection、host check/install 非阻塞竞争、candidate TTL/一次消费、空 install body/脱敏 503；L10-D 另锁定 HMAC request/response/replay/空 body、host-only artifact identity、disabled/activation/startup restore、response flush -> execute latch、CommitLost 无副作用、coordinator 顺序/恢复，以及 Windows/macOS 退出源码边界。真实下载验签、monitor stop/recheck、安装/restart 仍需最终 RC 平台样本 |
| 真实验收 | 每平台对安装、取消、停止失败与成功重启进行一次最终 RC 烟测 |
| 高风险提醒 | GET About 不联网；Host RPC token、ownership secret、完整 `Update`、URL/signature/artifact ID 都不得进入 Web/API/log/descendant。`POST /api/v1/update/install` 只接受 `{}` 且只消费 strict fresh approval 对应的 host candidate。源码 coordinator 已采用 response flush 后私有 commit，Tauri 内置 `download` 验签后才 pause，失败尝试 restore；CommitLost 不得触发任何副作用。Windows `Update::install()` 直接退出前必须确认 backend 终止，macOS 则先终止 backend并 prepare 后 `request_restart`。这些源码边界不能替代最终 RC 的真实篡改/取消/停止失败/成功重启样本。 |

L6-RRRRR 追加门禁：hosted check 锁竞争必须在 busy 后直接返回，不能写 `updates.checked` 或等待 SQLite；该样本与 install 私有 RPC 抛错后的 `finally` 释放是不同的阻断机制，均需由 Host RPC Python 并发契约覆盖。

<a id="task-api"></a>

## 14. API、SQLite 与存储基础设施

必读功能规则：[页面/单据/预览/皮肤](rules/WEB_UI.md)。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 接口流程第 1、3 至 5 节；数据算法第 5、12.1 节 |
| 首要入口 | `api/app.py::create_app`（组合顺序）、`api/routes/<领域>.py`（领域路由）、`api/common.py`（来源校验与认证 transcript）、`storage/repository.py::SQLiteRepository`、`storage/files.py`、`domain/models.py` |
| 必须联动 | AppState/服务、前端消费者、SSE 游标、文件编码、错误码和契约文档 |
| 产物与消费者 | OpenAPI/HTTP、SQLite、JSON/CSV、SSE |
| 最低自动化 | 完整 `tests/test_api_contract.py` + 命中业务测试；schema/事件变化再跑 monitoring/frontend |
| 真实验收 | 只有用户可见/进程时序变化才需要 localhost/浏览器；纯仓储变更仍需并发和坏数据边界测试 |
| 高风险提醒 | 路由不复制业务算法；新领域路由放 `api/routes/`、新领域用例放独立服务模块，不再向 `app.py` 或 `AppState` 堆加（ENG-03）；调整 `include_router` 顺序前核对重叠路径；SQLite settings 已用于 Agent 元数据与规则，通用 cache 表仍预留；新增表不能变成发票主存储；原子写失败不能吞掉 |

<a id="task-governance"></a>

## 15. 测试与文档治理

规则结构调整须核对本页快速索引、被移动规则、两份 Agent 入口及文档契约；无需为文档任务加载无关产品模块。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | 本页快速索引、架构总入口及被修改的专题；AGENTS 开工、验收、Git 与收尾规则；旧功能/故障回溯再读 `docs/legacy/OLD_WORKSPACE_CHANGELOG_INDEX.md` |
| 首要入口 | [文档导航](../README.md)与[操作指南](../USER_GUIDE.md)面向使用者，架构总入口与本页面向开发者。`tests/` 对应契约；`tests/test_development_documentation.py`、[收尾检查](#task-closeout)与脱敏历史索引 |
| 必须联动 | 新文件 -> FILE_MAP；接口/流程 -> INTERFACES；算法/schema -> DATA；任务影响 -> 本页；复杂原因及跨功能衔接注释 -> COMMENT_RATIONALE；`CHANGELOG.md` 新增记录 -> 中文；旧记录回溯 -> 脱敏索引 |
| 最低自动化 | 文档契约测试、所有本地 Markdown 链接及页内锚点、`git diff --check`。代码任务按风险加业务测试与 compileall |
| 真实验收 | 文档任务不冒充运行验收；测试任务也不能凭单测宣称 BAT/浏览器/选择器/包已通过 |
| 高风险提醒 | ruff 门禁在 `codex/v1.2-closure` 已覆盖 `E9/F/E7/B/E4/I`（全量含 `B904`/`B905`，见 [ENG-06](../PRODUCT_BACKLOG.md#eng-06)），并新增 5 个服务模块的 `mypy` 门禁（`follow_imports=skip`、`check_untyped_defs=true`）；`noqa: B023` 只用于本轮循环内同步调用的闭包，并在行尾写明原因，会被保存或延后调用的闭包须显式绑定变量。不维护固定测试总数或易漂移行数；CHANGELOG 历史记录可以保留当时数字，但快速入口不能把旧数字当当前事实。代码变更必须识别不由局部代码自明的衔接；跨功能交接处的注释要说明上游、下游、顺序/不变量与失败后果，而非逐字复述代码。原始非公开 Changelog 只能在私有归档人工查证，禁止复制、链接、暂存、提交或写入公开工作树。 |

<a id="task-handoff"></a>

## 开发工具：通用检查点与便携接手

全局调用是可选的用户级安装：工具本体与简短技能分开存放，CLI 通过 PATH 或明确路径调用。其它项目须显式选择 project/workspace；技能按交接意图触发，不安装轮询服务，也不改写各项目自己的规则。全局配置与私有状态不作为本仓库发布输入。

| 导航项 | 内容 |
|---|---|
| 首先阅读 | [交接协议](../AGENT_HANDOFF.md)、AGENTS 检查点/公开历史/Git 规则 |
| 首要入口 | `scripts/dev/agent_handoff.py`（标准库 CLI、引用映射、短摘要、现场采集、CAS、增量事件与投影）；`scripts/dev/build_agent_handoff.py`（白名单源码、固定运行时、便携 ZIP） |
| 必须联动 | AGENTS/CLAUDE 入口、本文档、FILE_MAP、DATA/INTERFACES/COMMENT 地图、实现状态和迁移清单 |
| 最低验证 | `tests/test_agent_handoff.py`、`tests/test_agent_handoff_packaging.py`、`tests/test_development_documentation.py`；当前平台解压后的内嵌运行时与实际接手演练 |
| 高风险提醒 | 检查点和模型审计日志在仓库外；不得打包私有数据、自动执行笔记命令、凭 actor 标签授予权限或把未知结果当失败重试。Windows 静态包验证不等于原生执行；工具不进入发票 API/主存储 |

## 16. 常用测试命令

Windows 项目环境：

```powershell
# 单个专题
.\.venv\Scripts\python.exe -m pytest tests\test_monitoring.py -q

# 多条相邻链路
.\.venv\Scripts\python.exe -m pytest tests\test_api_contract.py tests\test_frontend_contract.py -q

# 完整自动化与编译门禁
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m compileall src tests
```

静态检查、Rust 与 Vue 前端（与 CI 同口径）：

```bash
.venv/bin/python -m pip install --require-hashes --only-binary=:all: -r requirements/lint-tools-py314.lock
.venv/bin/ruff check src tests scripts
.venv/bin/mypy
(cd src-tauri && cargo fmt --check && cargo clippy --locked --all-targets -- -D warnings && cargo test --locked)
(cd frontend && pnpm install --frozen-lockfile && pnpm run typecheck && pnpm test && pnpm run build)
node --test tests/*.test.cjs
```

本机若禁止回环 TCP 连接，`local_http`/`host_rpc` 的四个真实 socket 测试会失败（不会再挂起），以 GitHub CI 结果为准。pytest 结束时 `tests/conftest.py` 会核对仓库 `runtime/`、`发票文件/`、`config/` 未被改写；只有本 checkout 正在运行服务时才设 `INVOICE_HUB_SKIP_REPO_STATE_GUARD=1`。

macOS 壳增量：

```bash
macos/InvoiceHubMac/.backend-venv/bin/python -m pytest
macos/InvoiceHubMac/.backend-venv/bin/python -m compileall src tests
(cd macos/InvoiceHubMac && swift test)
bash -n macos/InvoiceHubMac/script/build_and_run.sh
```

不要把旧文档中的固定通过数量当成当前预期；以本次 pytest 收集和结果为准。测试失败时先判断是否由本轮触发，但不能删除或放宽测试来掩盖真实回归。

<a id="task-closeout"></a>

## 17. 收尾与补漏

**有改动时，Agent 在最终回复和 `completed` 前主动更新。** 对照[开工](#task-start)时的文件与当前差异，包含本任务新增、删除、已暂存和已提交内容。按下表取所有命中行，保留他人的改动。只读问答无需改文档。

| 本任务改变了什么 | 更新哪里 |
|---|---|
| 任意项目变更 | [变更日志的「未发布」](../../CHANGELOG.md#未发布)，记录结果、验证与未覆盖项 |
| 功能、入口、结构或验收口径 | [实现状态](../../IMPLEMENTATION_STATUS.md)。用户操作变化改[使用指南](../USER_GUIDE.md)或所属指南，阅读路径变化改[文档导航](../README.md)。首页遵守 AGENTS 限制 |
| 分支集成、发布、验收进度、设计或待办 | 分别核对[分支归属](../BRANCH_STATUS.md)、[验收缺口](../MIGRATION_GAP_CHECKLIST.md)、[待办条目与索引](../PRODUCT_BACKLOG.md)。旧能力迁移或缺口变化同步验收清单 |
| 新增、移动、改名、删除文件或文档 | [文件地图](FILE_MAP.md)及引用。新文档须能从文档导航直接或经专题找到 |
| 模块关系、API、页面、状态、流程 | [架构总图](../DEVELOPMENT_ARCHITECTURE.md#overview)与[接口流程](INTERFACES_AND_FLOWS.md)中受影响的部分 |
| 模型、schema、公式、算法 | [数据算法](DATA_AND_ALGORITHMS.md) |
| 任务联动、最低验收、新风险 | 本页快速索引与任务行、所属规则、[设计原因](COMMENT_RATIONALE_MAP.md)。全局不变量写回 [AGENTS.md](../../AGENTS.md) |
| 平台入口、选择器、进程所有权、构建或打包 | [平台架构](PLATFORM_ARCHITECTURE.md)、[平台工作流](../MAC_WINDOWS_WORKFLOW.md)及对应平台 README |

例如 MCP 新增工具时，核对[接入说明和实测](../AGENT_ACCESS_DESIGN.md#client-acceptance)、[版本范围](../../IMPLEMENTATION_STATUS.md#agent-status)、[待办](../PRODUCT_BACKLOG.md#agent-01)与[待验项](../MIGRATION_GAP_CHECKLIST.md#agent-gaps)。检索旧名称和“未实现”“待开发”等描述，修正当前结论，保留历史记录。各页链接到同一份证据，避免重复维护状态。

**正常完成**　完成任务行要求的测试。使用项目 Python 在仓库根执行以下检查。第一条使用本任务的项目名与 ID，自定义私有根加 `--state-root`。

```sh
python -B -m scripts.dev.check_doc_sync --project "<项目名>" --task "<任务ID>"
python -m pytest tests/test_development_documentation.py
git diff --check
git diff --cached --check
```

- 第一条只读比对首次全仓库快照与当前工作树。有变更却未改日志、增删路径却未改文件地图时会报错。路径提示供逐项核对。若跨工作树、限定了范围或没有完整起点，按登记范围与实际差异人工核对并说明限制。Agent 须自行核实条目内容与证据。
- 文档契约检查导航可达性、链接、锚点和架构记录。修正遗漏后重跑。清理本轮临时文件，执行 `git status --short --branch --ignored`，分类说明 modified、deleted、untracked、ignored、warning 及真实默认配置、正式 BAT、浏览器前台、原生选择器和成品的覆盖范围。
- **中断或交接**　交接前把已改文档、待补位置和未验证项写入私有 `changes / verification / next_steps`，按[协议](../AGENT_HANDOFF.md)交出，保留未完成状态。意外关闭没有后台写入。接手时从[开工步骤](#task-start)核对最后记录之后的变化，补齐后再完成。

## 18. 相关入口

- [开发架构总入口](../DEVELOPMENT_ARCHITECTURE.md)
- [平台架构](PLATFORM_ARCHITECTURE.md)
- [完整文件地图](FILE_MAP.md)
- [接口与运行流程](INTERFACES_AND_FLOWS.md)
- [数据结构与算法](DATA_AND_ALGORITHMS.md)
- [注释与设计原因地图](COMMENT_RATIONALE_MAP.md)


<a id="task-temporary"></a>

## 临时识别工作区

原文件预览联动 `FilePreviewService`，最低增加 `test_file_preview.py`、打印相邻回归及临时预览 HTTP/Node 测试；浏览器覆盖队列/历史、PDF翻页、XML纯文本、失效清空、返回与窄屏。只改临时预览消费时无需重跑未变的原生选择器实现，但原生/成品未覆盖必须披露。

入口：`services/temporary_recognition.py`、`api/temporary_recognition.py`、`temporary_recognition.html`、`temporary-recognition.js/css`、首页与设置模板；Vue 独立入口为 `frontend/src/views/TemporaryRecognitionView.vue`、`temporary.ts`、`components/TemporaryPreview.vue`，与经典页共用后端。原生联动 Python/Rust Host RPC、native_dialogs 和 Tauri main/lib 的固定路径允许列表；不接入普通/成本投影或 monitor。

最低验收：`test_temporary_recognition.py`、`temporary_recognition.test.cjs`、`test_tauri_host_rpc.py`、API/前端/文档契约；Rust check；三份合成票的排序、渐进进度、历史改名、源删除/移动/替换拒绝、复制、自动打开设置、取消/重复点击/迟到响应；默认外观、两款皮肤和 no_skin 的桌面/390px。真实原生多选/OS拖入及平台成品未跑必须披露。

<a id="task-selection-workflow"></a>

## 勾选工作流（2026-10-09）

| 导航项 | 内容 |
|---|---|
| 修改入口 | AppState.prepare_invoice_trash/commit_invoice_trash、services/invoice_trash.py、platform/trash.py；cost_analysis.selection_cost_breakdown；page-index.js/page-detail.js |
| 必须联动 | 同源API、活动目录及monitor锁、源签名、幂等日志、投影重建、来源详情返回、静态版本、接口/数据/文件/注释地图 |
| 最低验收 | selection_workflow Python/Node、`tests/test_trash_restore.py`（回收站无覆盖/防链接安全还原）；API、成本、预览、打印、渐进读取和临时识别相邻回归；JS语法、文档契约；桌面/390px、两皮肤/no_skin、焦点、删除取消与撤销；原生Trash用合成文件验证，Windows未实测必须披露 |
| 高风险提醒 | 不删除真实资料验收；不能从回收站降级永久删除，不扩大家族选择；网络结果不明只GET日志，重启不重放；100项是名称窗口与后端批次限制，不应截断完整选择 |
