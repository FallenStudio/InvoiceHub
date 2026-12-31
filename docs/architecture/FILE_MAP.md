# InvoiceHub 完整文件地图

[文档导航](../README.md) · [架构总图](../DEVELOPMENT_ARCHITECTURE.md#overview) · [按问题找代码和测试](AGENT_TASK_MAP.md#quick-lookup)

按文件名搜索完整相对路径，或直接选职责。日期小节记录功能增量。版本归属见[实现状态](../../IMPLEMENTATION_STATUS.md)。

| 要找的文件 | 跳到对应分组 |
|---|---|
| 文档、标准与验收 | [目录规则](#directory-rules) · [文档职责](#doc-files) · [测试](#test-files) |
| 页面与桌面 | [Vue 工作区](#workspace-files) · [Tauri 宿主](#host-files) |
| 后端与后台任务 | [API](#api-files) · [服务](#service-files) · [监控](#monitor-files) |
| Agent 与 MCP | [网关与协议](#agent-files) · [预制任务与升级](#agent-presets) · [管理界面](INTERFACES_AND_FLOWS.md#agent-ui) |

历史参考包括 [macOS 内测记录](../release/L11_A_INTERNAL_ALPHA_PLAN.md)和 [Windows 旧预览手册](../release/WINDOWS_PUBLIC_PREVIEW_RUNBOOK.md)。[外部账套页面边界](../jierui/view-voucher-page.selectors.md)说明公开资料的范围。

## 2026-12-30 全系统三层可视化导览、多标签独立滚动与三方走查协同增强（BK-02 / COST-10 / WS-20~23 / AGENT-05）

- **全系统可视化导览与瘦身内联引导**：新增 `frontend/src/guides/guideRegistry.ts`（9 大模块定义、四大常用主链路 `总览 → 资料 → 经营 → 做账` 与共享 6 类资料规则）、`frontend/src/guides/guideContext.ts`（只读路由与目录状态投影、弹窗/草稿安全门禁）、`frontend/src/guides/guide.css`、`frontend/src/composables/useGuideTour.ts`（图谱与实景导览单例控制、多公司/来源变动自动撤回），以及 `frontend/src/components/guide/VisualAtlas.vue`、`frontend/src/components/guide/GuideDiagram.vue`、`frontend/src/components/guide/FolderRouteMap.vue`、`frontend/src/components/guide/LedgerFormula.vue`、`frontend/src/components/guide/SpotlightTour.vue`；主壳接入 `frontend/src/App.vue`（`?` 快捷键、导航锚点）与 `frontend/src/components/WorkspaceSidebar.vue`（使用 `frontend/src/icons.ts` 专属 `guide` 三折图谱图标的顶栏入口），瘦身 `FolderGuide.vue` 与 `LedgerGuide.vue` 消除目录名重复与零值噪音。回归见 `frontend/tests/guide-and-ux-wave.spec.ts`。
- **打包二进制/字节码隐私门禁与命名空间迁移（REL-PRIVACY-01）**：扩展 `src/invoice_hub/release/content_scan.py` 新增 `CARGO_ENCODED_RUSTFLAGS` 路径重映射及可执行文件/字节码/ZIP 二进制宿主路径扫描（含 UTF-16LE）；接入 macOS/Windows 构建与验包脚本（`tauri_alpha_release.py`、`tauri_public_preview.py`、`tauri_windows_portable.py`、`verify_tauri_{alpha,public_preview}.py`、`{build,verify}_windows_portable.ps1`、`macos/InvoiceHubMac/script/prepare_release_runtime.sh` 与 Windows Workflows）并新增回归测试 `tests/test_release_binary_privacy.py`；全仓活跃仓库链接、白名单、官网与 `NOTICE` 迁移至 `FallenStudio/InvoiceHub` 与 `fallenstudio.github.io`。
- **多标签独立滚动与目录单行操作**：`frontend/src/views/HomeView.vue` 与 `frontend/src/components/CompanyPanel.vue` 按标签与公司子页签隔离记忆并恢复 `.ws-content` 滚动位置；`frontend/src/components/CompanyDirectories.vue` 收口行操作为单行 + `⋯` Teleport 菜单；`frontend/src/stores/workspace.ts`、`WorkspaceConsistency.vue`、`DirectoryPanel.vue`、`MonthReview.vue` 接入公司隔离的 `WS-21/22` 跨模块返回条与隐藏公司路由隔离。
- **后端协同增强（BK-02 / COST-10 / WS-23）与前端消费**：新建 `src/invoice_hub/services/company_payroll_template.py` 与 `tests/test_company_payroll_template.py`，修改 `api/routes/{company_workspace,companies}.py`、`bank/vouchers.py`、`services/{company_files,company_payroll,company_ledger,company_views,cost_ledgers,invoice_list}.py`、`storage/generations.py`（补齐 `BK-02` 独立工资社保模板预览与无覆盖初始化、`COST-10` 成本参考金额实票/预填十进制拆分、`WS-23` 稳定投影单票去向只读查询）；前端同步更新 `CompanyPayroll.vue`、`CompanySalary.vue`、`api/{costV2,costWorkbench}.ts`、`CostLedgers.vue`、`DirectoryInvoices.vue`、`stores/homeTasks.ts`、`HomeTaskBoard.vue`（`WS-20` 两组独立加载更多）、`WorkspaceSettings.vue` 与 `SettingsAgentPanel.vue`（`AGENT-05` 作用域与三步就绪条）。回归见 `tests/test_company_payroll_template.py`、`tests/test_cost_workbench.py`、`tests/test_company_{ledger,views}.py` 与 `frontend/tests/guide-and-ux-wave.spec.ts`。

## 2026-12-29 工作区产品体验重构（M0a / M1 / M2 / M3）

- **M1 五模块导航、唯一公司上下文与单业务宿主**：`frontend/src/modules.ts` 与 `frontend/src/router.ts` 编排一级导览为总览 `/`、临时识别 `/temporary`、资料 `/data`、经营 `/business`、做账 `/bookkeeping`、核对 `/review` 加全局「工具」菜单（OCR / 电税只读核对 / Agent 与 MCP）与「设置」（侧栏顶部保留全局搜索发票、服务器链接与税务知识库 · 办税日历），新增独立月度核对路由 `/review/monthly` 与 `/review/monthly/:month/:kind`；`frontend/src/stores/companies.ts` 建立 `invoicehub.workspace.context.v2` 唯一公司真值，`frontend/src/stores/workspace.ts` 维护每公司独立标签组；新建 `frontend/src/components/CompanyBusinessHost.vue` 统一挂载凭证/工资/成本/核对/税费/单据唯一实例，退场公司右上角 `.company-tools` 隐藏齿轮与顶级「自动化」下拉；`DirectoryPanel.vue` 与 `DirectoryInvoices.vue` 完成工具栏分组、单主操作 +「更新 ▾」下拉、状态列单胶囊（恢复原生 `table-cell`）与长路径折叠。回归见 `frontend/tests/workspace-company-context.spec.ts`、`frontend/tests/workspace-route-compat.spec.ts` 与 `frontend/tests/business-host-singleton.spec.ts`。
- **M2 银行流水独立只读接口、受控对账单预览与四页签工作台**：新建 `src/invoice_hub/services/company_bank_transactions.py`（直接读取 `StatementRow` 原始收支、全快照 `match_receipts()`、快照头 `X-InvoiceHub-Bank-Snapshot` 409 隔离与独立完整性标记）与 `src/invoice_hub/services/company_bank_previews.py`（HMAC 签名、PDF-only、全路径防篡改对账单预览任务），并修复 `src/invoice_hub/services/company_bank_layouts.py` 显式目录绑定；路由接入 `src/invoice_hub/api/routes/companies.py` 与 `services/company_views.py`（纳入 OpenAPI，保持 `API_CONTRACT_VERSION` 不变）。前端新建 `frontend/src/components/BankWorkspace.vue`、`frontend/src/components/BankAccountSummary.vue`、`frontend/src/components/BankSourceIssues.vue`、`frontend/src/components/BankTransactionTable.vue`、`frontend/src/components/BankReceiptList.vue`、`frontend/src/components/BankTransactionDrawer.vue`，并接入 `DirectoryPanel.vue`、`frontend/src/api/client.ts`、`frontend/src/api/types.ts`、`frontend/src/api/preview.ts` 与 `SourcePreview.vue`。回归见 `tests/test_company_bank_transactions.py`、`tests/test_company_bank_previews.py`、`frontend/tests/bank-workspace.spec.ts` 与 `frontend/tests/bank-preview.spec.ts`。
- **M3 公司总览瘦身与独立全宽月度核对**：瘦身 `frontend/src/components/CompanyOverview.vue`（迁出嵌入式核对矩阵、完整月表、完整项目表与缩略图墙，新增最近银行摘要卡与前 5 条优先待办及直达 `/review/monthly` 入口）；拆分 `frontend/src/composables/useMonthReview.ts`、`frontend/src/components/MonthReviewMatrix.vue`、`frontend/src/components/MonthReviewDetail.vue`、`frontend/src/components/MonthReviewBankDetail.vue`、`frontend/src/components/MonthReviewInvoiceDetail.vue`、`frontend/src/components/MonthReviewDeductionDetail.vue` 与 `frontend/src/components/MonthReviewEvidence.vue`，重构 `MonthReview.vue` 并解除 `CompanyVouchers.vue` 内嵌核对弹窗。回归见 `frontend/tests/month-review-navigation.spec.ts` 与 `scripts/dev/month_review_e2e.mjs`、`scripts/dev/wave0_ux_e2e.mjs`、`scripts/dev/n1_automation_agent_e2e.mjs`、`scripts/dev/wave4_native_skins_e2e.mjs`。

## 2026-12-29 自愿开源支持（WS-18）

[设计规格](../SPONSOR_DONATION_DESIGN.md)（`docs/SPONSOR_DONATION_DESIGN.md`）和 `.github/FUNDING.yml` 对应官网 `#sponsor`。工作区由 `frontend/src/App.vue` 托管唯一的 `frontend/src/components/SponsorModal.vue`，导航和关于页复用 `frontend/src/components/HotCoffeeCup.vue`。交互见 `frontend/tests/sponsor-modal.spec.ts`，资源校验见 `tests/test_website.py`。

本机静态资源包括 `web/static/sponsor/coffee-iced-americano.webp`、`web/static/sponsor/coffee-latte.webp`、`web/static/sponsor/coffee-mocha.webp`、`web/static/sponsor/hot-cup-crimson.webp`、`web/static/sponsor/hot-cup-obsidian.webp`、`web/static/sponsor/hot-cup-watercolor.webp`、`web/static/sponsor/qr-alipay-19_9.png`、`web/static/sponsor/qr-alipay-39_9.png`、`web/static/sponsor/qr-alipay-9_9.png`、`web/static/sponsor/qr-wechat-reward.png`。

| 官网文件 | 内容 | 边界 |
|---|---|---|
| `website/assets/sponsor-coffee-americano.webp` | 官网 `#sponsor` 冰美式柔和立体透明底插画。 | 纳入 `website.py` 白名单，与 `web/static/sponsor/` 同源。 |
| `website/assets/sponsor-coffee-latte.webp` | 官网 `#sponsor` 暖白陶瓷拿铁柔和立体透明底插画。 | 纳入 `website.py` 白名单，与 `web/static/sponsor/` 同源。 |
| `website/assets/sponsor-coffee-mocha.webp` | 官网 `#sponsor` 深焙曜黑陶瓷摩卡柔和立体透明底插画。 | 纳入 `website.py` 白名单，与 `web/static/sponsor/` 同源。 |
| `website/assets/sponsor-qr-wechat.png` | 官网 `#sponsor` 微信赞赏码（已脱敏裁切并清除 EXIF）。 | 纳入 `website.py` 白名单，离线可读。 |
| `website/assets/sponsor-qr-alipay-9_9.png` | 官网 `#sponsor` 支付宝 ¥9.9 固定金额收钱码。 | 纳入 `website.py` 白名单，离线可读。 |
| `website/assets/sponsor-qr-alipay-19_9.png` | 官网 `#sponsor` 支付宝 ¥19.9 固定金额收钱码。 | 纳入 `website.py` 白名单，离线可读。 |
| `website/assets/sponsor-qr-alipay-39_9.png` | 官网 `#sponsor` 支付宝 ¥39.9 固定金额收钱码。 | 纳入 `website.py` 白名单，离线可读。 |

## 2026-12-22 捷锐导出与序时账隔离核对

`scripts/dev/voucher_import_check.py` 是离线开发验收脚本，只读工作区捷锐格式 XLSX、同目录导出快照及指定序时账副本。`tests/test_voucher_import_check.py` 复用凭证流水线的临时公司，以独立合成序时账核对。脚本不接入产品 API、外部导入 runner 或批次回写。

## 2026-12-22 月末结账前核查

`src/invoice_hub/services/company_month_close.py` 汇总月度核对、往来及抵扣、现行表索引和所选凭证详情。`api/routes/companies.py` 注册只读入口。`company_voucher_sources.py` 取完整重建结果，`company_vouchers.py` 交给详情读取，`company_voucher_versions.py` 记录其他现行表的待更正编号。`frontend/src/components/MonthClose.vue` 是 `MonthReview.vue` 与 `CompanyVouchers.vue` 共用的清单。测试与浏览器脚本见[任务导航](AGENT_TASK_MAP.md#task-auto-03c)。

## 2026-12-22 人工科目建议与分歧复核

`src/invoice_hub/services/company_voucher_habits.py` 从重建分录提取可核对的科目选择，读取同公司原审核表并汇总建议。`company_voucher_review.py` 记录和撤销人工选择，`bank/review_record.py` 校验私有字段，`bank/jierui.py` 随正式导出记载样本。`company_vouchers.py` 将建议交给 `frontend/src/components/CompanyVouchers.vue`。测试入口为 `tests/test_voucher_pipeline.py`、`frontend/tests/workspace-p3.spec.ts` 以及 `scripts/dev/voucher_pipeline_fixture.py` 和 `voucher_pipeline_e2e.mjs`。

## 2026-12-22 多账户、多税种与跨期冲销凭证

`src/invoice_hub/bank/voucher_checks.py` 核对申报资料中重复字段、账号映射、转账双方、缴款行与红蓝票累计余额。`bank/vouchers.py` 负责组合分录和进销存，`services/company_voucher_sources.py` 建立证据和前置凭证关系，`bank/jierui.py` 供预览与写出共同校验。测试见 `tests/test_bank_vouchers.py` 与 `tests/test_voucher_pipeline.py`。

## 2026-12-21 凭证备份空间与历史核查

`src/invoice_hub/services/company_voucher_archive.py` 只读核查配套目录和历史审核表，复用发布清单解析与历史文件名规则。公司路由及 `company_views.py` 核对本地来源。`frontend/src/components/VoucherArchive.vue` 在 `CompanyVouchers.vue` 内按需加载，可切换到 `VoucherBackups.vue` 核对同名历史。`VoucherRecovery.vue` 单独处理人工确认。验收从 `tests/test_voucher_pipeline.py`、`frontend/tests/workspace-p3.spec.ts` 和 `scripts/dev/voucher_pipeline_e2e.mjs` 进入。

## 2026-12-21 配套文件备份与人工确认恢复

`frontend/src/components/VoucherRecovery.vue` 是 `CompanyVouchers.vue` 的公司级恢复弹窗。`src/invoice_hub/api/routes/companies.py` 和 `services/company_views.py` 限定登记公司与本机来源，`services/company_vouchers.py` 管理写锁和冲突，`services/company_voucher_publication.py` 负责同批次归档、预览、校验与恢复。运行数据仅在私有公司 `做账草稿/配套备份/` 和草稿目录。验收见[任务导航](AGENT_TASK_MAP.md)。

## 2026-12-21 凭证发布中断与重连核查

`src/invoice_hub/services/company_voucher_publication.py` 负责工作区生成或改期时的三文件摘要、替换核对和配套文件撤回。`company_vouchers.py` 负责服务错误与审核表发布顺序，`company_month_review.py` 在关联审核表时复核。故障注入及 Windows 专项在 `tests/test_voucher_pipeline.py`。`scripts/dev/voucher_workbook_benchmark.py` 可单设首张记录数，`scripts/dev/voucher_pipeline_e2e.mjs` 在隔离公司核对版本冲突提示。

## 2026-12-21 凭证连续翻页与写入中断核对

`scripts/dev/voucher_workbook_benchmark.py` 增加跨平台连续翻页入口。`company_views.py` 为每个服务实例持有 `company_voucher_versions.py` 的单张复核记录缓存。`company_vouchers.py` 核对原件及写入结果，`CompanyVouchers.vue` 查询不确定的目标。守护测试位于 `tests/test_voucher_pipeline.py` 和 `frontend/tests/workspace-p3.spec.ts`。

## 2026-12-21 大型凭证工作簿稳定性

`scripts/dev/voucher_workbook_benchmark.py` 只在临时目录内复用 `tests/test_voucher_pipeline.py` 的合成公司与进销项投影，按操作分进程测量，可选 LibreOffice 无界面另存。读写由 `src/invoice_hub/bank/jierui.py`、`src/invoice_hub/bank/review_record.py` 与 `src/invoice_hub/services/company_vouchers.py` 实现，分录迁移、备份及月度追溯分别见 `company_voucher_rows.py`、`company_voucher_versions.py` 和 `company_month_review.py`。

## 2026-12-21 复核记录分页与损坏审核表核查

`frontend/src/components/VoucherHistory.vue` 供 `VoucherReview.vue` 与 `frontend/src/components/VoucherBackups.vue` 共用，按版本翻阅一张凭证的复核记录。`CompanyVouchers.vue` 在读取失败时打开 `VoucherBackups.vue` 查看同名备份。查询由公司路由经 `company_views` 进入 `company_vouchers.draft_history`，`company_voucher_versions` 负责备份枚举和筛选，`bank/jierui.py` 逐行校验。`scripts/dev/browser_e2e_support.mjs` 向场景提供临时夹具根目录，`voucher_pipeline_e2e.mjs` 在其中独占创建损坏样本。

## 2026-12-21 跨表差异与单张凭证恢复

`src/invoice_hub/services/company_voucher_versions.py` 负责同公司草稿差异、按页对照、恢复校验与备份。`frontend/src/components/VoucherVersions.vue` 由 `CompanyVouchers.vue` 打开，复用原单张保存。路由与服务位于 `companies.py`、`company_views.py`、`company_vouchers.py`，复核事件由 `company_voucher_review.py` 记录。

## 2026-12-20 凭证异常处理、复核历史与导出更正

- `src/invoice_hub/bank/review_record.py` 读写审核表内的分段记录，提供分录快照和审核阻断原因。`jierui.py` 同时用于读取、校验和记录实际导出号。
- `src/invoice_hub/services/company_voucher_review.py` 匹配原导出、计算差异、执行单张复核操作和重生成判断。`company_vouchers.py` 负责文件版本、锁、保存和改期。`company_voucher_rows.py` 负责增删行后的首行交接。
- `frontend/src/components/VoucherReview.vue` 是 `CompanyVouchers.vue` 的单张复核弹窗。覆盖 `tests/test_voucher_pipeline.py`、`frontend/tests/workspace-p3.spec.ts`、`scripts/dev/voucher_pipeline_e2e.mjs`。

## 2026-12-20 自动化凭证与当期来源核对

- `src/invoice_hub/services/company_voucher_sources.py` 汇集原始资料并核对分录。公司入口由 `company_views.py` 衔接 `company_vouchers.py`、`company_voucher_rows.py` 和 `company_export_jobs.py`，生成及格式写出由 `bank/vouchers.py` 和 `bank/jierui.py` 承担。
- `frontend/src/components/VoucherEvidence.vue` 显示原始资料。`CompanyVouchers.vue` 在 `WorkspaceModule.vue` 中衔接 `MonthReview.vue`、分录和导出确认。
- `tests/test_voucher_pipeline.py` 提供合成公司与回归。`scripts/dev/voucher_pipeline_fixture.py` 启动临时服务，`scripts/dev/voucher_pipeline_e2e.mjs` 验证五种外观和来源往返。

## 2026-12-19 网银文字 PDF 与回单字段核对

- `src/invoice_hub/bank/pdf_layout.py` 读取文字坐标、表外标签、跨页列与多张回单。`bank/layouts.py` 校验映射和独立月度证据，`workpaper.py` 将确认结果交给 `models.py`、`checks.py` 与 `matching.py`。公司层由 `services/company_bank_layouts.py`、`company_bank_recognition.py`、`company_bank.py` 和 `api/routes/company_workspace.py` 提供预览、复用及账簿提示。
- `src/invoice_hub/mcp/tools.py`、`services/agent_gateway.py`、`services/agent_redaction.py` 与 `frontend/src/stores/agents.ts` 接入 bank 模块，`frontend/src/components/BankLayouts.vue` 展示核对结果和建议。构建产物在 `web/static/app/`。
- `tests/test_bank_pdf.py` 生成跨页、倒序、非标准标签与回单样本，`tests/test_agent_gateway.py`、`tests/test_mcp_stdio.py`、`frontend/tests/workspace-p3.spec.ts` 和 `scripts/dev/workspace_p3_fixture.py`、`scripts/dev/workspace_p3_e2e.mjs` 覆盖只读边界及页面。

## 2026-12-30 公司资料放置与账簿说明

- `frontend/src/components/FolderGuide.vue` 由公司向导、设置、目录表和本地目录详情共用。按六类主用途或当前自定义目录显示格式、路径、读取步骤与核对入口。与 `frontend/src/relations.ts` 共享目录用途及来源规则。
- `frontend/src/components/LedgerGuide.vue` 在总览、发票账簿展示两侧来源、期间规则、合并副本与未计入原因。来源缺口提示由 `frontend/src/format.ts` 提供。前端回归见 `frontend/tests/company-setup.spec.ts`、`frontend/tests/companies.spec.ts`。浏览器场景见[专项说明](../BROWSER_E2E.md)。

## 2026-12-19 月度核对、收付款分摊与凭证追溯

- `src/invoice_hub/services/company_month_review.py` 读取各类资料、校验本地确认和分摊请求，并为选定的审核表建立凭证索引。入口在 `src/invoice_hub/api/routes/companies.py`，往来计算仍由 `src/invoice_hub/services/company_settlement.py` 负责。
- `frontend/src/components/PaymentAllocation.vue` 从发票或流水进入单笔收付款分摊，`frontend/src/components/invoicing/SalePlanLookup.vue` 从销项票号只读查看本公司历史计划。两者复用工作区弹窗。
- `tests/test_company_month_review.py` 覆盖目录归期、确认、分摊、失效和凭证关联。`frontend/tests/month-review.spec.ts` 覆盖失联重查、绑定变化、分摊余额和候选计划。`scripts/dev/month_review_e2e.mjs` 与 `scripts/dev/wave4_native_skins_fixture.py` 共用隔离公司。

## 2026-12-18 月度资料核对与开票衔接

- `frontend/src/components/MonthReview.vue` 在公司总览按月显示资料缺口、待办与业务明细，复用 CompareSources 和 CompareGallery 查看原件。
- `frontend/src/components/SourceCoverage.vue` 为登记、设置和月度核对提供只读候选目录对照。`CompanyCreateForm.vue` 展示六类对应关系，已登记根目录显示清单原值。仅 `CompanySettings.vue` 接收用户选择并填入映射草稿。
- `scripts/dev/month_review_e2e.mjs` 用隔离的 Wave4 公司验证历史核对、批量导入、缩放拖选和经典预览。

## 2026-12-18 月底核对体验评估

`docs/design/month-review-prototype.html` 为 [WS-16](../PRODUCT_BACKLOG.md#ws-16) 独立合成原型。演示按月查来源和核销差异，不访问业务目录或产品接口。

## 2026-12-16 税务月历、来源与排序（TAX-03 / TAX-04 / TAX-05）

| 入口 | 本次职责 |
|---|---|
| `src/invoice_hub/services/tax_kb_http.py` | 单次 HTTPS 请求处理与空闲连接管理。由 `tax_kb_providers.py` 驱动，应用退出时由 `TaxKnowledgeService.close` 回收。 |
| `frontend/src/taxKbMarkdown.ts`、`TaxKbReader.vue` | 全文与精简提问、修订提醒、回填笔记的文档地区和税种。 |
| `src/invoice_hub/services/tax_kb_catalog.py` | 纯解析模块。校验统一库业务与场景树、12366 指南目录归属，识别事项小节，净化两类供用户点击的附件元数据。 |
| `frontend/src/components/TaxKbNoteViewer.vue`、`TaxKbReader.vue` | 已缓存笔记引用、修订、引文官网入口，点击未缓存引文携带父文档编号，阅读器展示附件和原文效力说明。 |
| `frontend/src/components/TaxKbReader.vue`、`frontend/src/stores/taxKb.ts` | 原文级别和栏目标签与列表一致，切换文档清旧详情，阅读后回显缓存，读取失败按文档 ID 核对官网入口。 |
| `frontend/src/components/TaxFilingCalendarCard.vue`、`frontend/src/prototype.css` | 七列网格、截止事项聚合、视口约束的悬浮详情、触屏点击和非当月事项。 |
| `TaxKnowledgeBase.vue`、`SettingsTaxKbPanel.vue`、`frontend/src/stores/taxKb.ts` | 两种查询模式、主源选栏、两个专项与官网入口、查询和阅读传参及排序。常用词由浏览器本地管理。检索与设置共用 15 个范围，总局、江苏、上海优先，目录按需展开，设置按所选地区探测。按已复核地区提供电税入口，列表分列查询范围和站点，支持顶部跳页、原页重试及阅读返回定位。 |
| `src/invoice_hub/services/tax_kb_providers.py`、`services/tax_kb.py`、`storage/tax_kb_cache.py`、`api/routes/tax_kb.py` | 12366 公开搜索与净化正文、统一知识库栏目适配、本机缓存与官方候选隔离、排序与官网 URL 校验。三源按需分页、分页面缓存、动态法条详情、文号与发文日期核对。目录查询、引用核验与 v3 缓存增量迁移。 |

## 2026-12-16 税务公开知识库三源补齐、起始页办税日历布局与低门槛交互优化（TAX-01，已合流 N2）

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/services/tax_kb_providers.py` | 修复全部 36 省 `ZNHD_PROVINCES` 的 12366 官方 9 位 `ssjg_code`、新增 `resolve_province_for_region()` 地市码回退省级与当月截止优先排序；接入免登录总局法规库在线检索 `_search_fgk()`（白名单 `www.chinatax.gov.cn/search5/search/s` + 严格白名单 `http://→https://` 升级）与 `<meta name="ArticleTitle">` / `<div class="arc_cont">` 纯净正文提取。 |
| `src/invoice_hub/services/tax_kb.py`、`src/invoice_hub/api/routes/tax_kb.py` | 检索新增 `scope=auto\|online\|local` 参数（`scope=local` 强制仅查本机缓存不联网），透出 `source_id`/`issuer`/`publish_date`/`region_code` 与三源状态开关 `fgk_search_enabled`/`znhd_search_enabled`/`calendar_enabled`；日历接口支持地市码回退并返 `region_label`。 |
| `frontend/src/components/TaxFilingCalendarCard.vue` | 新建可复用 12366 免登录月度办税日历卡（月份步进、36 省市地区切换、当月截止高亮、紧凑 4 项展开/收起、离线一键开启联网及快捷入口），分别挂入起始页顶部与知识库「月度办税日历」页签。 |
| `frontend/src/views/HomeView.vue`、`frontend/src/components/WorkspaceSidebar.vue`、`frontend/src/modules.ts` | 起始页无打开标签时将 `<TaxFilingCalendarCard>` 置于顶部、原欢迎区与状态卡（`.ws-start-welcome`）整体下移；侧栏新增「税务知识库 · 办税日历」常驻直达按钮，并更新自动化税务子栏目摘要。 |
| `frontend/src/stores/taxKb.ts`、`frontend/src/components/TaxKnowledgeBase.vue`、`TaxKbReader.vue`、`SettingsTaxKbPanel.vue`、`TaxProposalApprovals.vue`、`styles.css`、`prototype.css` | 知识库默认「全部（法规 + 问答）」页签并新增「月度办税日历」页签、顶部实况灯与一键联网/离线切换、搜索栏显式「联网 + 本机 / 仅查本机」范围分段、一键热搜芯片与来源标记；阅读器默认开启附带原文全文与 3 步免配置 AI 辅助卡并上移至右栏首屏；设置页新增三源能力总览条（保持零 `<code>` 与技术详情折叠）；修复 390px 隐式网格溢出与暗色条款高亮过渡帧对比度，并重建 `web/static/app/`。 |
| `tests/test_tax_kb.py`、`frontend/tests/tax-kb.spec.ts`、`scripts/dev/wave0_sources_taxkb_{fixture.py,e2e.mjs}` | 补齐 `fgk` 检索/正文净化/9 位机关码/`scope=local` 合成后端单测、起始页日历上置顺序与低门槛交互 Vitest，及带离线三源合成桩与容器右边界防溢出校验的真实 Chrome E2E。 |

<a id="agent-presets"></a>

## 2026-12-22 财税 MCP 双路检索、固定提示词与「试试这样用」引导（TAX-06）

- `src/invoice_hub/mcp/prompts.py` 封闭注册 5 个只读财税 MCP 固定提示词（`tax_clause_lookup`、`tax_policy_compare`、`tax_qa_and_solution`、`tax_company_check`、`tax_filing_deadline_check`），执行 ASCII 地区码/年月与单行防注入校验，仅返回 `role: "user"` 模板。
- `src/invoice_hub/mcp/protocol.py` 在 `initialize` 声明 `"prompts": {}` 并实现 `prompts/list` / `prompts/get`；`src/invoice_hub/mcp/tools.py`、`services/tax_kb.py`（`calendar(..., local_only=...)`）、`services/agent_gateway.py` 与 `services/agent_redaction.py` 新增 L0 只读工具 `invoicehub.get_tax_calendar`（总计 28 个工具）及公开日历字段脱敏放行；`services/agent_adapters.py` 升级双路检索 `SKILL.md` 并维护三代官方哈希追溯（`_LEGACY_SKILL` / `_PRESET_SKILL` / `SKILL`）。
- `frontend/src/taxKbPrompts.ts` 定义 5 条零公司 PII 的通用财税提问示例及「附带双路核验指令 / 简洁问法」双模式；`frontend/src/components/TaxAgentPromptExamples.vue` 提供一键复制与剪贴板失败手动复制兜底（零 `<code>` / `<pre>` / `v-html`），分别挂载于 `SettingsAgentPanel.vue` 与 `TaxKnowledgeBase.vue`（顶部可折叠入口）并重建 `web/static/app/`。
- 回归覆盖 `tests/test_mcp_stdio.py`、`tests/test_tax_mcp_tools.py`、`tests/test_agent_policy.py`、`tests/test_agent_gateway.py`、`tests/test_agent_adapters.py`、`frontend/tests/{tax-kb,n1-automation-agent-ui}.spec.ts` 及 `scripts/dev/{n1_automation_agent_e2e.mjs,wave0_sources_taxkb_e2e.mjs}`。

## 2026-12-16 Agent 版本联动

- `services/agent_adapters.py` 负责条目检测与更新预演。`frontend/src/stores/agents.ts`、`SettingsAgentPanel.vue` 和 `AgentPresetTasks.vue` 展示入口状态，阻止明显未就绪的配置继续发起任务。
- `services/agent_gateway.py` 发布私有启动标识和授权工具目录。`mcp/client.py` 负责重连，`mcp/protocol.py` 通知客户端刷新。回归见 `test_mcp_stdio.py`、`test_agent_adapters.py` 和 `test_release.py`。

## 2026-12-15 Agent 预制任务

- `src/invoice_hub/mcp/presets.py` 定义四项工具、参数约束、底层工具映射与摘要字段。
- `src/invoice_hub/services/agent_presets.py` 保存短期回执并生成指令。`api/routes/agents.py` 负责准备、请求打开、查询，只有网关写回执行结果。
- `src/invoice_hub/platform/windows.py::open_preset_client` 只向系统提交固定协议，macOS 同时指定客户端包标识。
- `frontend/src/components/AgentPresetTasks.vue` 在 Agent 设置页生成指令、尝试打开客户端并核对回执。
- `tests/test_agent_presets.py` 覆盖三种配置、独立 stdio 重启、摘要、权限、回执与旧 Skill 所有权。浏览器联调复用 `scripts/dev/n1_automation_agent_e2e.mjs`。

## 2026-12-15 v1.2 缺陷与衔接收口（已合流本地 N2）

- 成本参考（BUG-07/08）：`src/invoice_hub/projections/{cost_analysis,costs}.py` 共用 `_invoice_status()` 与 `_reference_key_values` 空白折叠分组键，回归见 `tests/test_summary_and_costs.py`。
- TAX-01 三字段与公司级解读笔记：`src/invoice_hub/services/{company_registry,company_detection}.py`、`frontend/src/components/CompanySettings.vue` 增可选三字段；`src/invoice_hub/api/routes/tax_kb.py`（该次收口共 20 条，开发线新增目录后共 21 条）、`services/tax_kb.py`（接入 `company_views.require_local_source` 与按目录共享 `RLock`）、`storage/tax_kb_notes.py`（回收站禁降级 `unlink()`、悬空/祖先符号链接检查、可选 `DELETE ?revision=` CAS）与 `frontend/src/{stores/taxKb.ts,components/{WorkspaceModule,TaxKnowledgeBase,TaxKbReader,TaxKbNoteViewer,TaxKbNoteEditorModal}.vue}` 实现显式作用域、弹窗快照锁存与只读来源拦截；回归见 `tests/test_tax_kb*.py`、`frontend/tests/tax-kb.spec.ts`。
- AUTO-02/04 模板、额度参考与分卷：`src/invoice_hub/invoicing/templates.py` 增三类辅助模板及公式注入/`all_text` 读回防护；`src/invoice_hub/api/routes/invoicing.py`（共 12 条路由含 `GET .../storage`）与 `services/invoicing_staging.py` 实现 fail-closed 容量查询与原子预检历史分卷；`frontend/src/components/invoicing/{DraftPlan,DraftDesk,useDraft}.*` 增 `credit_quota` 只读参考、`ETAX_RECOVERY_REQUIRED` 提醒与写后容量刷新；回归见 `tests/test_invoicing_{templates,workflow}.py`、`frontend/tests/invoicing-drafts.spec.ts`。
- BUG-09 装饰皮肤与 ENG-06 静态门禁：`web/static/skins/{ink-pulse,animal-island}/skin.css` 经典裸元素与 `.shell` 改为 `:where(body:not([data-page="workspace"]))` 隔离，`frontend/src/{styles,prototype,costWorkbench}.css`、`CostCart.vue`、`services/skins.py`（清空 `HIDDEN_BUILTIN_SKINS`）与 `scripts/dev/cost_v2_e2e.mjs`（五外观与满载弹窗对比度断言）完成收口；`pyproject.toml`、`requirements/lint-tools*` 与 `.github/workflows/ci.yml` 启用 ruff `B904/B905/E4/I` 与 5 服务模块 `mypy`（`check_untyped_defs = true`）。

## 2026-12-14 AUTO-04 电税只读前后端

- `src/invoice_hub/api/routes/etax.py` 在 `src/invoice_hub/api/app.py` 注册，每请求组装服务。
- `src/invoice_hub/services/etax_readonly.py` 负责载荷边界、暂存、账面差异和回写。`src/invoice_hub/storage/tax_kb_cache.py` 提供不初始化库的只读检索。
- `tests/test_etax_readonly.py` 覆盖离线流程、相邻文件兼容与失败保护。
- `frontend/src/api/etaxReadonly.ts` 定义本地电税类型、响应结构校验、防重键与禁数字强转的离线 JSON 解析及零回显错误码映射；`frontend/src/components/etax/useEtax.ts` 管理公司隔离的会话级未决写入锁、409/超时只读查 `applied_previews` 恢复与 `ETAX_RECOVERY_REQUIRED` 硬锁定。
- `frontend/src/components/AutomationEtaxReadonlyView.vue`、`frontend/src/components/etax/EtaxDesk.vue`、`frontend/src/components/etax/EtaxSnapshotsPanel.vue`、`frontend/src/components/etax/EtaxPrefilingPanel.vue`、`frontend/src/components/etax/EtaxWritebackPanel.vue` 接入三色实时护栏、主体绑定确认、七类快照暂存（离线 JSON + 预填表/回执表单）、申报前逐栏分差与红灯阻断、回执预演与二次确认回写，并通过 `WorkspaceModule.vue` 与 `modules.ts` 挂载。
- `frontend/tests/etax-readonly.spec.ts` 与 `scripts/dev/etax_readonly_e2e.mjs` 分别覆盖组件故障/恢复单测与真实 FastAPI + Chrome 三外观双尺寸回归。

## 2026-12-14 本地单票工作台

- `frontend/src/api/invoicingDrafts.ts` 定义请求、版本和读回校验。`frontend/src/components/invoicing/useDraft.ts` 管理公司内的写入锁与恢复。
- 同目录 `frontend/src/components/invoicing/DraftDesk.vue` 管理列表、日期与 2 MiB 容量提示条（写入/确认后自动刷新，区分 `warning`/`blocked` 及不可自动分卷文件），`frontend/src/components/invoicing/DraftProfile.vue` 管理核准档案，`frontend/src/components/invoicing/DraftPlan.vue` 处理选行、电税 `credit_quota` 只读参考（含非本期警示与 `ETAX_RECOVERY_REQUIRED` 提醒）与预演，`frontend/src/components/invoicing/PlanTable.vue` 展示服务端计划，`frontend/src/components/invoicing/DraftProgress.vue` 处理读回、暂存和确认。
- `frontend/tests/invoicing-drafts.spec.ts` 与 `scripts/dev/invoicing_drafts_e2e.mjs` 分别覆盖模拟故障与真实合成公司流程。

## 2026-12-14 图标与皮肤

- `src/invoice_hub/services/skins.py` 控制内置可见性（`codex/v1.2-closure` 已清空 `HIDDEN_BUILTIN_SKINS` 恢复两款装饰皮肤，N2 合流前仍隐藏），`api/app.py` 注入工作区图标，`services/notifications.py` 补同步未读数。
- `frontend/src/App.vue`、`components/SettingsAppearancePanel.vue` 与 `stores/notifications.ts` 负责事件、选择和绘制。`scripts/dev/wave4_native_skins_fixture.py` 提供跨标签测试未读样本。
- `src-tauri/src/main.rs` 负责启动、重显、打印窗和退出，`host_rpc.rs` 分发选择与计数，`app_icon.rs` 管理合成、缩放、平台更新与回滚。

## 2026-12-14 COST-09 / AUTO-05 波次 2

- `frontend/src/components/WorkspaceModule.vue` 按公司保留 `frontend/src/components/CompanyCostsV2.vue`，四台账与经营工具共用计划日。独立经典页保留。
- `frontend/src/api/costWorkbench.ts` 定义台账、来源、选行和多票契约。`frontend/src/components/CostLedgers.vue` 处理口径、分页和版本，`frontend/src/components/CostEvidence.vue` 复用 `frontend/src/components/SourcePreview.vue` 展示原票。
- `frontend/src/components/CostEdit.vue` 预览并确认别名、商编、预填和行级规则。`frontend/src/components/CostRules.vue` 提供五类模板。`frontend/src/components/CostCart.vue` 编排多票预检、模板（中文全称选项与 390px 堆叠/有界横滚提示）与批次，保留单票高级入口。
- `frontend/src/costWorkbench.css` 使用主题令牌与 390px 满宽抽屉规则，`frontend/src/components/WsModal.vue` 支持右侧抽屉。`frontend/tests/cost-workbench.spec.ts` 与 `scripts/dev/cost_v2_e2e.mjs` 覆盖组件和合成公司五外观双尺寸（含两款装饰皮肤满载抽屉对比度断言与 `cart-{skin}-desktop` 截图）实跑。

## 2026-12-13 COST-09 / AUTO-05 波次 1

- `src/invoice_hub/api/routes/cost_workbench.py` 注册公司台账、预览、购方、推荐与批次。`src/invoice_hub/api/routes/costs.py` 保留单票并分派多票。
- `src/invoice_hub/services/cost_ledgers.py` 负责四视图、历史统计与原票引用，`src/invoice_hub/services/invoicing_suggestions.py` 查本公司历史与脱敏推荐。
- `src/invoice_hub/services/cost_batches.py` 做多票守恒预检、实表导出和占位命令，`src/invoice_hub/services/cost_pending.py` 校验记录并按销项计算未核销量。
- `tests/test_cost_workbench.py` 覆盖[接口与存储边界](INTERFACES_AND_FLOWS.md#cost-wave1)，`tests/test_source_bindings.py` 守护远程隔离。

## 2026-12-10 财税专业化行业税负图谱深化设计与交互原型（AUTO-03 × TAX-01/02，纯文档与原型）

| 文件 | 职责与联动 |
|---|---|
| `docs/design/industry-tax-atlas-prototype.html` | 独立全脱敏合成交互原型（不进入正式构建与 `web/`）：按 `WORKSPACE_UI_STANDARD.md` 令牌支持浅/深色切换，内置 8 大高频主行业、4 维实时口径（身份/省份/准则/兼营持产）、5 种非纯表格视图（全链路涉税流图 / 分层税负积木卡含小微 300 万临界点演示 / 场景税率决策树 / 12 个月办税节奏轴 / 速查表）、本公司《税费种认定》叠层与政策变动告警演示、右侧三层教学+A 级原文+本省 12366 抽屉及按行业演练沙箱预览。 |
| `docs/AUTOMATION_WORKFLOWS_AND_SPECIALIZATION_DESIGN.md` | 新增 §4.4：沉淀行业税负图谱与税务公开知识库（`TAX-01` / `TAX-02`）深度绑定设计，明示五大客观瓶颈、L1/L2/L3 三层混合查询架构、5 种交互展示形态、5 层双向绑定闭环与《税费种认定》合规红线。 |

## 2026-12-09 自动化下拉导航与设置注册表（N1-1 / AUTO-01）及本机 Agent/MCP 管理界面（N1-2 / AGENT-01/02）

| 文件 | 职责与联动 |
|---|---|
| `frontend/src/settingsRegistry.ts` | 声明式设置中心注册表（4 组 15 项，含 `#agent`、作用域标签与中英文同义关键词检索 `filterSettingsGroups`）；由 `frontend/src/settingsHelpers.ts` 重导出并被 `WorkspaceSettings.vue` 消费。 |
| `frontend/src/stores/agents.ts` | 本机 Agent & MCP 共享 Pinia Store，封装原有 13 条 `/api/v1/agents/*` 管理接口（状态、配对两步流、吊销、三客户端适配器 dry-run 预演/应用、规则 CAS、权限模拟、审批查询/决断与活动游标分页），严禁在未知审批失败时自动重发 POST。 |
| `frontend/src/components/SettingsAgentPanel.vue`、`frontend/src/components/AgentClientIcon.vue` | 设置中心第 15 分类 `#agent`（「连接与识别」组）与 3 款桌面客户端矢量图标（WorkBuddy、ChatGPT/Codex、Claude Code）：网关运行态、两步配对向导（300 秒一次性配对码、永不展示原始令牌）、吊销确认、一键配置外部客户端 dry-run diff 预演与重启提示、规则预设/CRUD/409 CAS 重载及权限模拟器；遵守零裸露 `<code>` 与 `<details>` 折叠约束。 |
| `frontend/src/components/AgentApprovalModal.vue` | 挂载于 `App.vue` 的全局实时询问卡片（监听 SSE `agent.prompt_requested/resolved`）：承接 `agent_approval` 五选一 + 10 分钟倒计时与 `agent_tax_proposal` 纯文本预览（零 `v-html`），未知响应锁定按钮并只读重查 `GET /api/v1/agents/approvals/{id}`。 |
| `frontend/src/components/AgentActivityModal.vue` | 挂载于 `App.vue` 的分页 Agent 活动审计弹窗（`GET /api/v1/agents/activity?limit=50&before_seq=...`），按事件分类筛选并只展示工具名、参数字段名、脱敏级别、耗时与审批结果。 |
| `frontend/src/components/AutomationInvoicingView.vue` | 「自动化 › 自动化开票」子工作流视图：展示六步受控安全协议、绝不自动开具红线、直达成本分析「库存与开票」预估开票入口与 `pt:20260401`/`mx;20250501` 能力状态，通道 B 挂载本地单票工作台。 |
| `frontend/src/components/AutomationEtaxReadonlyView.vue` | 「自动化 › 电税只读取数与对账」子工作流视图：展示永久不做自动申报边界、实时后端三色只读矩阵，并挂载本地公司 `EtaxDesk` 核对工作台（远程服务器来源只读禁写）。 |
| `frontend/tests/n1-automation-agent-ui.spec.ts` | N1-1 / N1-2 前端 Vitest 回归：覆盖「自动化」下拉与 5 子工作流、设置 15 分类关键词筛选、`SettingsAgentPanel` 两步配对/适配器 diff/`recovery_required`/409 CAS/权限模拟/吊销、全局 5 选 1 询问卡、税务提案防重发及活动游标分页。 |
| `scripts/dev/n1_automation_agent_fixture.py`、`scripts/dev/n1_automation_agent_e2e.mjs` | 独立隔离真实 Chrome 合成 E2E 夹具与脚本（隔离临时 `HOME` 与短路径 `runtime_dir`）：端到端验收自动化下拉与子栏目、15 项设置筛选、`#agent` 真实网关配对/适配器 dry-run/权限模拟/活动日志及 SSE 唤醒税务提案审批落盘。 |

联动修改：`frontend/src/modules.ts`（`bookkeeping` 标签升级为「自动化」并新增 `AUTOMATION_WORKFLOWS` 注册表，保留 `/bookkeeping` 路由与向后兼容）、`frontend/src/App.vue`（左栏「自动化」悬停/点击分离下拉菜单、SSE `agent.*` 监听、左栏 Agent 徽标入口与双全局弹窗挂载）、`frontend/src/components/WorkspaceModule.vue`（5 子栏目切换与保留做账 6 页签公司级缓存）、`frontend/src/components/WorkspaceSettings.vue`（侧栏关键词过滤、概览 Agent 状态卡与 `#agent` 挂载）、`frontend/src/components/TaxProposalApprovals.vue`（与全局弹窗共用 Pinia 队列、逐请求锁和回执核查）、`frontend/src/icons.ts`、`frontend/src/prototype.css`、`frontend/tests/settings.spec.ts`、`scripts/dev/{wave0_sources_taxkb_e2e,workspace_p3_e2e}.mjs` 与重建产物 `web/static/app/`。

## 2026-12-09 成本分析 V1/V2 统一收敛重构（COST-09）与开票预估→任务包/官方模板打通（AUTO-05）

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/services/cost_invoicing_bridge.py` | `CostInvoicingBridgeService`：基于与「库存与开票」同一完整投影代际，将勾选的待开品目组装为 `BlueDraft`/`BatchInvoice`，纯 `Decimal` 校验 `INV-B01`–`B10` 与库存防卖超预警，输出 `invoicehub.invoicing_task_package/1` 任务包并支持内存就地填充用户上传的 `pt:20260401` / `mx;20250501` 空白官方模板；只读零落盘、不挂 `AppState`。 |
| `src/invoice_hub/api/routes/costs.py` | 新增 `POST .../invoicing-package/preview` 与 `POST .../invoicing-package/export-template`（15 MiB 有界无重复键 JSON + 同源保护 + `TemplateRefused` 422 结构化返回）。 |
| `frontend/src/components/CostInvoicingModal.vue` | `AUTO-05` 合规预检、三层解释展开、Agent 任务包 JSON 复制与空白官方 `.xlsx` 模板上传填充下载弹窗（硬红线：绝不自动点击开具）。 |
| `frontend/src/components/CompanyCostsV2.vue`、`CostStockInvoicing.vue`、`WorkspaceModule.vue`、`frontend/src/api/costV2.ts` | `COST-09`：去除外层 V1/V2 割裂双页签（经典表退为次级兼容入口），将 9 平铺页签收敛为 3 级工作流（`库存与开票参考` / `毛利与风控` / `规则与台账设置`），默认首屏直达总表（同屏展示结存成本与参考单价、支持勾选发起开票）；同步重建 `web/static/app/`。 |
| `tests/test_cost_invoicing_bridge.py`、`frontend/tests/{cost-stock-invoicing,cost-v2-tabs}.spec.ts`、`scripts/dev/cost_v2_e2e.mjs` | 补齐任务包预览/防卖超/双官方模板导出/同源保护后端回归、三级工作流与开票弹窗前端单测及真实 Chrome 合成 E2E 回归。 |
| `docs/COST_ANALYSIS_UNIFIED_REDESIGN.md` | 2026-12-09 `/grill-me` 锁定的终版统一「成本分析」设计蓝图（v1 台账骨架 + 显式三态实票/预填口径 + 规则模板与数量加权历史开票均价 + 模糊检索/自定义别名 + 购物车式多票「待开票清单」与两波次实施验收规格）。 |

## 2026-12-08 开票业务层官方双实表引擎升级与量化批量开票 Skill（AUTO-05 / BE-P4-05 续）

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/invoicing/explanations.py`、`rules.py` | 新增 `INV-B10`（官方模板范围/行数 2000 预警 5000 阻断/煤炭/农产品/电子烟/卷烟/涉税服务/附加要素），并按 `pt:20260401` & `mx;20250501` 补齐全部 7 类特定业务要素与条件互斥校验。 |
| `src/invoice_hub/invoicing/templates.py` | 新增 `excelVersion` 检测与双官方多表模板就地填充引擎（`pt:20260401` 4 表关联含 `L3:O3` 四级区划与 `3-特定业务信息` 按 `Row 1` 分区定位；`mx;20250501` 2 表含 `*简称*` 剥离与 `商品数量`/`商品单价` 映射），并扩展 `invoice_booking`/`invoice_verification`/`customs_payment` 三类辅助模板填充器；保留隐藏表与数据验证、防 Excel 公式注入（拒 `= + - @ \t \r` 及去前导空白 `=`）与 `cell.data_type="s"` 全文本 `@` 写入、`re.ASCII`/真实日历日期/拒 `-0.00`、折扣行折算正数 `折扣金额` 及 `all_text` 多表/单表读回核对，兼容旧单表接口。 |
| `docs/skills/etax-batch-invoice-template/SKILL.md`、`docs/skills/etax-batch-invoice-template/references/official-template-schemas.md` | 脱敏版本化 Agent Skill 与官方双模板 104+39 列完整字段字典、全部下拉验证枚举、通道路由决策树、成本分析「开票预估」→ 模板导入 → 回流核销 5 阶段作业流及报错排查表（硬禁自动点击开具）。 |
| `tests/test_invoicing_rules.py`、`tests/test_invoicing_templates.py` | 补齐 7 类特定业务、`INV-B10` 及合成同构 `pt:20260401` / `mx;20250501` 多表工作簿回归（仓库不存放官方二进制模板或真实企业信息）。 |

## 2026-12-08 Wave 4：原生 Vue 模块迁移（W4-1）与装饰皮肤协调/项目重命名历史/经典首页标签（W4-2）

| 文件 | 职责与联动 |
|---|---|
| `frontend/src/components/WorkspaceOcr.vue` | 原生 Vue OCR 工作台组件（替代 `ClassicModuleView` iframe）：读取并提交 `/api/v1/ocr/*` 任务与结果，复核/回写并适配工作区外观与窄屏布局。 |
| `frontend/src/components/WorkspaceConsistency.vue` | 原生 Vue 一致性核对组件（替代 `ClassicModuleView` iframe）：展示与重算目录一致性差异报告，支持公司上下文联动。 |
| `frontend/src/components/WorkspaceDocuments.vue` | 原生 Vue 单据工作台组件（替代 `ClassicModuleView` iframe）：入库单/出库单候选、单据预览与导出，并消费首页经 `sessionStorage` 传入的批量入库交接草稿。 |
| `frontend/src/components/BookkeepingMapping.vue` | 原生 Vue 做账映射规则组件（替代做账「映射规则」iframe）：按 `setup.account_catalog` / `aux_catalog` 就绪态按需加载科目与辅助核算，预览影响 `impact_hash` 并保存规则。 |
| `frontend/src/components/BookkeepingSetup.vue` | 原生 Vue 账套设置组件（替代做账「账套设置」iframe）：管理账套期初/档案、默认折叠 `<details>` 技术详情、`WsModal` 迁移确认与基线冲突保护。 |
| `frontend/tests/wave4-native-modules.spec.ts` | Wave 4 Vitest 单测：覆盖 5 个原生 Vue 业务组件渲染、批量入库交接、`BookkeepingMapping` 未初始化门控及 `CompanyProjects` 重命名历史与别名移除交互。 |
| `tests/test_wave4_polish.py` | Wave 4 后端专项回归：覆盖 `项目归属.json` 的 `rename_history`、`POST /api/v1/companies/{id}/projects/aliases/remove` CAS/409、`GET /api/v1/invoices?tag=` 与装饰皮肤工作区解封契约。 |
| `scripts/dev/wave4_native_skins_fixture.py` | 独立合成 FastAPI E2E 夹具（临时根目录、合成 XML 发票与预设全局标签），不触碰本机默认配置或真实业务目录。 |
| `scripts/dev/wave4_native_skins_e2e.mjs` | Wave 4 真实浏览器 E2E 脚本：验证 5 个原生 Vue 模块零 iframe、批量入库交接、项目重命名历史/移除映射、经典首页标签/批量改项目及 5 种外观在 `1280×800` 与 `390×844` 下零溢出零报错。 |

联动修改：后端 `src/invoice_hub/services/{company_projects,company_views}.py` 与 `src/invoice_hub/api/routes/{companies,invoices}.py`（`rename_history`、别名移除接口、经典首页标签筛选与 `active_company`/`tag_definitions` 附加）；`src/invoice_hub/api/workspace.py`（`WORKSPACE_ISOLATED_SKINS = frozenset()` 解除工作区两款装饰皮肤隔离）；皮肤样式 `web/static/skins/{ink-pulse,animal-island}/skin.css`（追加 `body[data-page="workspace"]` 协调规则，不破坏经典选择器契约）；经典首页 `web/templates/index.html`、`web/static/css/selection-workflow.css`、`web/static/js/page-index.js`（标签筛选器、销售方色点、右键/`Shift+F10` 三态打标签与批量改项目弹窗，同步递增 `?v=20261208-wave4-tags-projects-1`）；前端 `frontend/src/{api/types.ts,prototype.css}`、`WorkspaceModule.vue`、`CompanyProjects.vue` 与构建产物 `web/static/app/`；回归测试 `tests/test_frontend_contract.py`、`tests/test_workspace_frontend.py`、`frontend/tests/{app,appearance}.spec.ts`。

## 2026-12-07 工作区交互升级、应用内通知红点、回收站安全撤销与监控修复

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/services/notifications.py` | `NotificationService`：封装 SQLite 通知读取/已读/清空与未读计数变化时的 Tauri Host `set_notification_badge` 同步；挂于 `app.state.notifications`，不进入 `AppState`。 |
| `src/invoice_hub/api/routes/notifications.py` | 3 条 `/api/v1/notifications*` 路由（列表、标记已读、清空），写操作同源校验并同步驱动 Host 图标未读红点。 |
| `frontend/src/stores/notifications.ts` | Pinia 通知中心状态、`notification.created` SSE 增量接入及动态 Canvas SVG/PNG `#appIconLink` 浏览器 favicon 红点数字合成。 |
| `frontend/src/scrollLock.ts` | 共享 `html.ws-modal-open` 引用计数滚动锁（`acquireScrollLock` / `releaseScrollLock`），供 `WsModal` 与发票预览抽屉遮罩共用，避免叠加关闭提前解锁。 |
| `frontend/src/snackbar.ts` | 底部居中浮出 `.ws-snackbar` 响应式状态与 `showUndoSnackbar` / `dismissSnackbar`（右侧带「撤销」按钮并防止并发重复触发）。 |
| `frontend/src/tooltip.ts` | 全局 `v-tooltip` 指令（300ms 悬停延迟出现、移出/失焦/Esc 立即隐藏、视口测量夹取、剥离原生 `title` 防止双重系统气泡并写入 `data-tooltip`）。 |
| `frontend/src/components/InvoicePreviewZoomStage.vue` | 居中对称缩放舞台组件：支持 `0.50–3.00` 工具栏缩放、鼠标滚轮以视口中心为支点均衡缩放、拖拽平移与重置。 |
| `frontend/src/components/WsInfoTip.vue` | 轻量化 `i` 图标提示组件（`.ws-info-tip`），复用 300ms 气泡机制收纳长段说明文案。 |
| `tests/test_notifications_and_badge.py` | 应用内通知生命周期、200 条有界上限、`99+` 整数传递与 Host 徽标 RPC 同步回归。 |
| `tests/test_trash_restore.py` | `restore_from_trash` 防覆盖/防符号链接、发票/工作区文件/文件夹/公司 4 条回收站撤销恢复端点及内部路径隐藏契约回归。 |
| `frontend/tests/preview-zoom-backdrop.spec.ts` | `SourcePreview` / `ServerPreviewDrawer` 左侧半透明遮罩与高亮关闭按钮、`InvoicePreviewZoomStage` 滚轮/边界缩放 Vitest 回归。 |
| `frontend/tests/toast-snackbar-tooltip.spec.ts` | 2 秒 Toast 队列、`showUndoSnackbar` 撤销/错误回退、300ms Tooltip 时序、`NotificationPopover` 与动态 favicon 红点 Vitest 回归。 |
| `scripts/dev/wave0_ux_fixture.py` | 独立合成 FastAPI E2E 夹具（临时根目录、合成 PDF/XML 发票、未读通知与隔离废纸篓还原），不触碰本机默认配置或真实废纸篓。 |
| `scripts/dev/wave0_ux_e2e.mjs` | Wave 0 UX 真实浏览器回归脚本：通知中心红点清空、全目录增量/全量双按钮、居中缩放预览与左侧遮罩、300ms Tooltip、删除撤销 Snackbar 及浅/深色/390px/`?no_skin=1` 校验。 |

联动修改：后端 `monitoring/daemon.py`（无锁事件队列、`PollingObserver` 回退、稳定文件等待与有限重试）、`monitoring/state.py`（移除 Windows PowerShell `NotifyIcon` 改为 `NOTIFY_IN_APP` SQLite/SSE 通知）、`services/monitor_bridge.py`（子进程 `PYTHONPATH` 兜底）、`services/monitor_control.py` / `services/app_state.py` / `api/app.py` / `api/main.py`（启动/切换监控自动拉起，不增改 `AppState` 公开契约）、`services/company_refresh.py` / `api/routes/companies.py` / `api/routes/monitor.py`（全目录 `mode="incremental" | "full"` 刷新与重建）、`platform/trash.py` / `services/invoice_trash.py` / `services/workspace_files.py` / `services/company_folders.py` / `api/routes/{invoices,workspace_files,company_folders,companies}.py`（内部回收路径与 4 条安全还原路由）、`platform/host_rpc.py` / `api/routes/system.py` / `storage/repository.py`；Tauri 宿主 `src-tauri/src/{app_icon,host_rpc,main}.rs`（纯 Rust RGBA 图标右上角红点绘制与 `SetNotificationBadge` 命令）；前端 `frontend/src/{main.ts,App.vue,toast.ts,prototype.css,api/types.ts}`、`frontend/src/stores/companies.ts`、`frontend/src/views/{HomeView,TemporaryRecognitionView}.vue` 与工作区目录/预览/设置/成本组件、回归测试 `tests/test_monitoring.py` / `tests/test_company_refresh.py` / `frontend/tests/{app,selection-summary-and-refresh}.spec.ts`，以及构建产物 `web/static/app/`。

## 2026-12-08 税务公开知识库免登录三源适配与 K1.5 全局解读笔记（TAX-01 / W0-4）

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/storage/tax_kb_notes.py` | `TaxKnowledgeNotesStore`：纯标准库 YAML Frontmatter 解析/序列化、安全 `note_id` 路径隔离与符号链接拒绝、原子写入、`revision` CAS（409）与独立于 `cache.sqlite` 的 `notes/*.md` 仓储。 |
| `src/invoice_hub/services/tax_kb_providers.py` | 新增 36 省 `znhd.<省>.chinatax.gov.cn:8443` 精确白名单与端口隔离、2 MiB 流式 gzip 防炸弹解压、`https_post_transport`、`znhd` 检索/正文/答复依据关联解析与 `12366` 月度办税日历适配。 |
| `src/invoice_hub/services/tax_kb.py` | 集成 `TaxKnowledgeNotesStore`、`calendar`（TTL 缓存与诚实未公布态）、`put_insight`（零 PII + `clause_ref` 机检 + 联动钉选）及全局笔记 CRUD 与实时 `stale_refs` 验鲜。 |
| `src/invoice_hub/api/routes/tax_kb.py` | 扩展至 21 条路由（16 条全局 `/api/v1/tax-kb/*` + 5 条公司级 `/api/v1/companies/{company_id}/tax-kb/notes*`），支持可选 `DELETE ?revision=` CAS，维持同源写保护、JSON 重复键拒绝（400）与大小限额。 |
| `tests/test_tax_kb.py`、`tests/test_tax_kb_notes.py` | 补齐 36 省 `:8443` 白名单/gzip 炸弹/`znhd`/`12366`/公司三字段本地匹配合成单测，及全局与公司级笔记只读来源 409/共享写锁/回收站禁永久删除/悬空及祖先符号链接/重复键/防路径穿越/零 PII/`stale_refs`/清缓存保留/CAS 409/同源测试。 |
| `frontend/src/components/TaxKbMarkdownView.vue` | 共享无 `v-html` 受控 Markdown 块级渲染器（支持笔记内 `[依据：...]` 按钮触发左栏条款高亮）。 |
| `frontend/src/components/TaxKbNoteEditorModal.vue` | `WsModal` 全局/本公司笔记新建/粘贴 `.md`/编辑弹窗（打开时快照 `draftCompanyId` 漂移锁存、按域显示文案、自动预填关联文档、零 PII 拦截提示与联动钉选）。 |
| `frontend/src/components/TaxKbInsightModal.vue` | `WsModal` 单篇三层导读卡导入/更新弹窗（支持 `clause_ref` 机检反馈与联动钉选）。 |
| `frontend/src/components/TaxKbNoteViewer.vue` | 全局/本公司笔记独立阅读视图（顶部 `stale_refs` 告警、按域文案与只读来源禁写、复核态切换、导出 `.md`、带 `revision` 确认删除及一键进入双栏对照阅读）。 |
| `frontend/src/components/TaxKbReader.vue`、`TaxKnowledgeBase.vue`、`SettingsTaxKbPanel.vue` | 升级列表 4 Tab（含全局/本公司笔记切换与只读来源门禁）、右栏双标签同屏对照、36 省地区列表、附带全文+回填模板开关及设置页笔记目录/在线三源展示。 |
| `frontend/src/taxKbMarkdown.ts`、`frontend/src/stores/taxKb.ts`、`frontend/src/prototype.css`、`frontend/tests/tax-kb.spec.ts` | 扩展 `[依据：...]` AST 节点、显式 `noteCompanyId` 与轮次失效的笔记/导读/日历 store 动作、双栏双标签样式、K1.5 及公司级作用域单测与构建产物 `web/static/app/`。 |
| `scripts/dev/wave0_sources_taxkb_{fixture.py,e2e.mjs}` | 注入合成笔记与隔离回收函数，覆盖在线接入徽标、Tab 4 全局笔记、切双栏对照、笔记跳原文高亮及清缓存保留笔记真实 Chrome 回归。 |

## 2026-12-07 税务公开知识库 Vue 3 双栏阅读器与设置面板（TAX-01 K1 前端）

| 文件 | 职责与联动 |
|---|---|
| `frontend/src/taxKbMarkdown.ts` | 纯 TypeScript 安全 Markdown 解析器（零 `v-html`、`https://` 外链白名单校验、`compactClauseText` / `findClauseBlockIndex` 条款锚定定位）与脱敏 MCP 提问构造器 `buildTaxKbAgentPrompt`。 |
| `frontend/src/stores/taxKb.ts` | 税务公开知识库 Pinia 状态库：对接 `/api/v1/tax-kb/*` 8 条接口、请求轮次竞态丢弃、409 冲突/422 PII/`503 TAX_KB_OFFLINE_UNCACHED` 解析及中文字典。 |
| `frontend/src/components/TaxKbInlineRuns.vue` | 受控行内 Markdown 节点渲染子组件（加粗/斜体/代码标记/HTTPS 安全外链，不生成原生 HTML）。 |
| `frontend/src/components/TaxKbReader.vue` | 65/35 税务政策双栏阅读器（可折叠右栏、390px 分段切换、修订/废止置顶横幅、`[依据：clause_ref]` 跳转高亮、划词/快捷 MCP 复制、钉选常驻、`ai_draft` 隔离标识、12366 问答与未缓存离线态）。 |
| `frontend/src/components/TaxKnowledgeBase.vue` | 知识库主视图（联网/缓存条、权威筛选、PII 警告、公司匹配、挂接 `<TaxKbReader>` 与税务提案审批卡）。 |
| `frontend/src/components/TaxProposalApprovals.vue` | TAX-02 本机提案审核：纯文本预览、显式批准/拒绝、未知结果只查询同一回执并禁止自动重发。 |
| `frontend/src/components/SettingsTaxKbPanel.vue` | 设置 › 税务知识库（`#tax-kb`）：联网开关、16—256 MiB 上限 CAS、清理未钉选/弹窗确认全部清空、SHA-256 种子 JSON 导入、7 个官方白名单源探测；遵守零 `<code>` 与技术详情默认折叠。 |
| `frontend/tests/tax-proposal-approvals.spec.ts` | 税务提案纯文本预览、明确批准、未知结果回执查询与不重发 Vitest 回归。 |
| `frontend/tests/tax-kb.spec.ts` | TAX-01 K1 前端单测：防 XSS 与安全链接、PII 422 原因、修订置顶、条款跳转高亮、钉选与预算 409、离线未缓存 503、划词/快捷 MCP 复制、`ai_draft` 隔离及公司本地匹配。 |
| `scripts/dev/wave0_sources_taxkb_fixture.py` | 独立合成 FastAPI E2E 夹具：小规模公司档案、挂载/SFTP 双来源及 SHA-256 签名种子包（不触碰本机默认配置）。 |
| `scripts/dev/wave0_sources_taxkb_e2e.mjs` | Wave 0 W0-2/W0-3 真实 Chrome E2E：设置 14 项 `#sources` 与 `#tax-kb`、阅读器双栏与条款高亮、做账「税费」三标签切换、浅/深/`?no_skin=1`/390px 零溢出与零报错。 |

联动修改：`frontend/src/api/client.ts`（`ApiError.data` 保留结构化 `detail` 字典字段 `reasons`/`revision`）、`frontend/src/settingsHelpers.ts`（`tax-kb` 哈希解析）、`WorkspaceSettings.vue`、`WorkspaceModule.vue`（做账「税费」保留默认 `CompanyTax` 并挂接「公开税法知识库 / 本公司政策候选」）、`modules.ts`、`router.ts`、`App.vue`、`.tax-kb-*` 与 `.pill-danger` 样式（`prototype.css`）、`settings.spec.ts`（14 项设置与 `#tax-kb` 面板回归）及构建产物 `web/static/app/`。

## BE-P4-02 Agent 事件与审计文件

`services/agent_gateway.py` 复用 `storage/repository.py` 查询允许事件、记录与分页审计。`mcp/protocol.py` 和 `mcp/client.py` 转发资源订阅。`api/routes/agents.py` 暴露活动管理查询，`services/diagnostics.py` 导出审计事件头。`tests/test_agent_activity.py` 守护同步、权限、真实 stdio 订阅和支持包。

<a id="agent-files"></a>

## 2026-12-07 本机 Agent L0 网关（BE-P4-01）

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/cli.py` | `invoicehub mcp` 和 `invoicehub agent call`；只连接现有网关，不创建 AppState 或拉起后台。 |
| `src/invoice_hub/mcp/__init__.py` | 无导入副作用的 MCP 包入口。 |
| `src/invoice_hub/mcp/protocol.py` | 有界 UTF-8 换行 JSON-RPC、initialize/initialized、工具发现与工具结果。 |
| `src/invoice_hub/mcp/client.py` | 同一 root/config/runtime 的只读路径解析、私有凭据与本机连接；无自动重试。 |
| `src/invoice_hub/mcp/tools.py` | 封闭 14 个 L0 的严格 Pydantic Schema、≤200 分页与数据不是指令的描述。 |
| `src/invoice_hub/mcp/transport.py` | 内部有界帧、严格 JSON、Unix peer UID 与 Windows 管道客户端。 |
| `src/invoice_hub/platform/agent_pipe.py` | Windows 当前 SID、protected DACL、双向进程 SID 与非远程 Named Pipe。 |
| `src/invoice_hub/services/agent_gateway.py` | 独立生命周期、令牌会话、工具服务复用、授权任务、限额、调用前后范围/策略复核。 |
| `src/invoice_hub/services/agent_store.py` | 私有令牌/化名密钥、SQLite 哈希元数据、规则/吊销双锁和 revision CAS。 |
| `src/invoice_hub/services/agent_policy.py` | 具体程度与 deny/ask/allow、明细级别、关闭字段和限额的纯决策。 |
| `src/invoice_hub/services/agent_redaction.py` | 网关返回单独脱敏、稳定 HMAC、动态键保护、汇总白名单与 fail-closed 扫描。 |
| `src/invoice_hub/services/agent_adapters.py` | 三种客户端配置/Skill 的零写 diff、精确插入/移除、私有备份、双锁 CAS 与失败事务状态。 |
| `src/invoice_hub/api/routes/agents.py` | 同源管理 API；不接受 Agent 令牌作为 HTTP 授权。 |
| `scripts/tools/invoicehub.py` | 源码与发布核心共用的启动器，设置随包 src 后转交 CLI。 |
| `tests/test_tax_mcp_tools.py` | TAX-02 工具目录、全文/条款校验、全局笔记 PII/CAS/法规修订安全。 |
| `tests/test_agent_gateway.py` | 配对/授权/吊销/策略漂移/限额、全部 L0 HTTP 服务字段一致与真实发票投影零写入。 |
| `tests/test_agent_policy.py` | 规则优先级/期限/粒度、稳定化名、汇总、未知字段与扫描阻断。 |
| `tests/test_agent_adapters.py` | 三客户端字节保留、CAS、链接/坏文件/冲突、Skill 所有权与失败恢复状态。 |
| `tests/test_mcp_stdio.py` | MCP 握手/帧边界、真实 stdio/CLI 子进程与关闭应用时零启动/零配置写入。 |
| `docs/architecture/rules/AGENT_ACCESS.md` | 本机 Agent 授权例外与强制接入边界。 |

联动已有 `api/app.py` lifespan、`pyproject.toml` console script、`release/build_core.py` / `build_manifest.py` / 两类 Windows 验包白名单与三类 Tauri staging 白名单；不扩展 AppState 公开方法。

## 2026-12-06 税务公开知识库 K1 后端底座（TAX-01 / BE-P4-03）

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/storage/tax_kb_notes.py` | 全局外部 Agent 税务解读笔记；PII 双边界检查、法规快照、revision CAS、文件锁与原子 Markdown 保存。 |
| `src/invoice_hub/storage/tax_kb_cache.py` | `TaxKnowledgeCache`：`runtime/local_state/tax_kb/cache.sqlite`（WAL）有界缓存；A/B 权威级与来源类型校验（C/D 拒收）、按 `byte_size` 的 LRU（钉选豁免）、钉选/上限冲突 409、修订关系回填、`clause_ref` 机检与 `stale` 传播、trigram FTS5 与短词 LIKE 回退、搜索 TTL 与候选登记、来源可达性、仅 A 级可建 `rule_links`、种子全有或全无导入。 |
| `src/invoice_hub/services/tax_kb_providers.py` | `TaxKnowledgeProvider` 协议；`OfficialWhitelistProvider` 硬编码 7 个官方主机、逐跳重定向复核、解析到非公网即阻断、单跳 8s+守护线程限时、2 MiB 上限、HTML 仅留文本的 Markdown 清洗、文号/发布日期提取与保守权威分级；`check_outbound_query` 出站防泄漏；`RemoteIndexProvider` 预留槽位。默认未配置在线检索入口。 |
| `src/invoice_hub/services/tax_kb.py` | `TaxKnowledgeService`：联网优先检索与 `cache_fresh` / `offline_cache` / `local_cache` 降级、详情写穿与 304 续期、过期缓存诚实降级、`TAX_KB_OFFLINE_UNCACHED`、本地公司抽象标签匹配、设置 revision CAS、钉选/清理/种子导入；公司清单只读，不可读时停止联网。 |
| `src/invoice_hub/api/routes/tax_kb.py` | 8 条 `/api/v1/tax-kb/*` 路由；写端点同源校验、JSON 415/413/400 边界与 `TaxKnowledgeError` → `{code,message}`；由 app 工厂挂到 `app.state.tax_kb`。 |
| `tests/test_tax_kb.py` | 合成官方页面与进程内 HTTP mock（真实 socket/DNS 被阻断）：白名单/重定向/内网解析、出站 PII、XSS 清洗、写穿→断网降级、LRU 保留钉选、修订置顶、`clause_ref` 伪造、种子校验与 HTTP 契约。 |

## 2026-12-29 首页周期 Markdown 待办与日历联动（`home_tasks`）

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/services/home_tasks.py` | `HomeTaskService`：`runtime/local_state/home_tasks.sqlite3`（WAL、进程打开锁 + RLock + `BEGIN IMMEDIATE`）独立存储首页日/周/月/年 Markdown 待办、关联日与完成日，支持批量 Markdown 导入（上限 50 条）、办税日历来源幂等去重、按月日历统计与单日联动活动记录；不存发票主数据，不改 `AppState`。 |
| `src/invoice_hub/api/routes/home_tasks.py` | 5 条 `/api/v1/workspace/tasks*` 路由（列表/创建与批量导入/清空已完成/更新/删除）；写端点同源校验、JSON 415/413/400 重复键与大小边界；由 `api/app.py` 挂到 `app.state.home_tasks` 并配置 `private, no-store` 与 lifespan 关闭。 |
| `tests/test_home_tasks.py` | 15 项合成数据测试：日/周/月/年校验与跨年 ISO 周、批量导入与上限、办税日历幂等去重、完成日期与按月日历统计、删除返回恢复载荷、清理已完成、同源写保护与重启持久化。 |

## 2026-12-13 开票草稿、精确读回与核销（AUTO-02 / BE-P4-05 第 2 部分）

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/services/invoicing_automation.py` | 只读服务原语：`verify_draft_exact_match` 以纯 `Decimal` 按序全等核对读回字段；`InvoicingAutomationService.prepare_cost_bound_selections` 重读 COST-08 并按公司、revision、来源状态与剩余量绑定品目选择。不持久化，不访问电税。 |
| `tests/test_invoicing_staging.py` | 守护精确名称/规格/单位、分级容差、行数、总额和非有限 Decimal 拒绝。 |
| `src/invoice_hub/api/routes/invoicing.py` | `api/app.py` 注册 12 条本地公司路由（档案、计划、读回、暂存、确认、状态列表与 `GET .../invoicing/storage` 容量只读查询）。 |
| `src/invoice_hub/services/invoicing_plans.py` | 核准档案、逐票补充与用户改码，复用单票预检生成计划。 |
| `src/invoice_hub/services/invoicing_staging.py` | 公司级草稿版本、读回、暂存、按状态恢复计划列表、fail-closed 2 MiB 容量查询与原子预检历史分卷（根目录 `expected_identity`、逐卷读回、终态 `draft_revision == 3`），确认调用 COST-08 原子写入数量与回执。 |
| `tests/test_invoicing_workflow.py` | 合成公司全链路、分批核销、列表恢复、并发、重启、损坏文件和来源冲突回归。 |

## 2026-12-04 开票与用票确定性业务层第 1 部分（AUTO-02 / BE-P4-05）

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/invoicing/__init__.py` | 纯领域包说明：零浏览器、零电税、零公司文件 I/O，不提供任何开具、作废或提交动作。 |
| `src/invoice_hub/invoicing/explanations.py` | `Finding`（block/warn/info）与 `EXPLANATIONS` 三层解释目录；所有 `INV-*` 码必须登记，引用 2022 指南章节并标 `POLICY_REVIEWED=False`。 |
| `src/invoice_hub/invoicing/rules.py` | 蓝字前置门禁 `check_blue_draft`（`INV-B01`–`B06`、`B08`）、删除守卫（`B07`）与多格式按票号分组（`B09`）；纯 `Decimal`，拒收浮点，未知事实阻断。 |
| `src/invoice_hub/invoicing/red_letter.py` | 红冲路径判定（`INV-R01/R02/R04`）、72h 确认单状态（`R03`）、纸票作废守卫（`R05`）与号段角色状态机（`R06`）。 |
| `src/invoice_hub/invoicing/usage_risk.py` | 三色风险勾选门禁及 `INV-U01`–`U08`：用途确认范围、不可撤销勾选、农产品边界（不内置扣除率）、逐期回退、跨期到票、四类预警、海关稽核与入账标识状态机/对账。 |
| `src/invoice_hub/invoicing/templates.py` | 填写用户提供的空白官方 Excel 模板：按表头名称或用户映射定位列，不内置官方列位；必填列缺失、表头歧义、非空模板、宏或门禁阻断即拒绝，写后逐格读回核对并输出核对清单。 |
| `tests/test_invoicing_rules.py` | `INV-B01`–`B09`、`R01`–`R06`、`U01`–`U08`、三色风险与解释目录完整性的纯函数回归。 |
| `tests/test_invoicing_templates.py` | 合成模板（非官方副本）回归：表头识别/映射、必填列与歧义拒绝、宏与超大文件拒绝、门禁阻断不导出、精度与读回、批量流水号与项目信息。 |

本节记录纯规则层。后续的[公司级开票流程](INTERFACES_AND_FLOWS.md#invoice-draft-flow)已接入 HTTP 与本地工作台，未开放 MCP 开票写工具。

## 2026-12-03 「关于与更新」4 卡片离线弹窗升级与诊断支持包真实脱敏（WS-14）

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/about_documents.py` | 随包内置用户向离线只读文本源：`release_notes_payload`、`privacy_notice_payload`、`acknowledgements_payload` 与诊断支持包固定自查提示 `SHARE_REVIEW_NOTICE`，在全部源码测试与正式包中零网络提供中文/分类视图，不直接读取工程提交日志 `CHANGELOG.md`。 |
| `tests/test_ws14_about_and_redaction.py` | `WS-14` 后端与打包契约回归：覆盖支持包 `SupportPackageRedactor` 对系统主目录/用户名/公司目录/公司名与令牌/邮箱/手机/18 位税号/银行账号遮盖（同时保留本机 `diagnostic_summary` 原路径与小写 `sha256`/`target_id`）、纯本地零网络关于端点与固定外链白名单，以及 `PRIVACY.md` / `THIRD_PARTY_NOTICES.md` 版本与 Tauri 2 依赖同步校验。 |

联动修改：`src/invoice_hub/version.py`（集中维护 `DEVELOPER_NAME`、`DEVELOPER_URL`、`PRIVACY_URL`、`NOTICES_URL`）、`src/invoice_hub/services/about.py`（暴露 `developer` 与新增离线读取/固定外链白名单键）、`src/invoice_hub/services/diagnostics.py`（新增 `SupportPackageRedactor`、在 `export_support_package()` 写入 `redaction_applied`/`share_review_notice` 并遮盖包内全部 JSON/日志路径与敏感字段）、`src/invoice_hub/services/app_state.py`（为 `DiagnosticsService` 注入只读已登记公司列表供给脱敏器）、`src/invoice_hub/api/routes/settings.py`（新增 `GET /api/v1/about/release-notes`、`/privacy`、`/acknowledgements`）、`PRIVACY.md`（中英完整说明与诊断包脱敏边界）、`THIRD_PARTY_NOTICES.md`（升级至 `1.0.0` 并补全 Tauri 2 / Rust 依赖）、`src/invoice_hub/release/{build_core,source_snapshot,verify_portable,verify_tauri_windows_portable}.py`、`scripts/dev/{tauri_alpha_release.py,tauri_windows_portable.py,verify_release_source.ps1}`、`tests/test_tauri_windows_portable.py`（双平台与源码快照纳入 `NOTICE`/`PRIVACY.md`）；前端 `frontend/src/api/types.ts`、`frontend/src/components/{SettingsAboutPanel,SettingsDiagnosticsPanel,FeedbackDialog,WorkspaceSettings,WorkspaceModule}.vue`、`frontend/src/App.vue`、`frontend/tests/settings.spec.ts` 与构建产物 `web/static/app/`。

## 2026-12-02 成本分析 V2「库存与开票」四态核销与合同价偏差对照（COST-08 / COST-05）

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/services/cost_reconciliation.py` | `CostStockInvoicingService` 与无 I/O 四态核销引擎（`build_stock_invoicing_view` / `_reconcile_row`）：基于 `CompanyCostService._snapshot` 同一完整代际并排比对购入数量、手填开票预估与销项实票数量（`unissued` / `estimate_only` / `auto_reconciled` / `actual_only` / `mismatch` / `oversold` / `needs_review`），生成 SHA-256 差异指纹与未确认告警，按 `preview_hash` + `confirm: true` + `PRICING_LOCK` 原子读写 `<company_root>/成本开票预估.json`；严格隔离实际毛利、账面库存核对、凭证结转与经典 v1 快照。 |
| `frontend/src/components/CostStockInvoicing.vue` | 成本分析 V2「库存与开票」视图：4 张核销概览卡片、品目与状态过滤、经典表手填数一键带入草稿、行内十进制预估输入与「对齐销项」快捷操作、吸底未保存操作条（`Esc` 放弃、`409` 保草稿重读、`5xx`/失联锁定只查询）、`WsModal` 保存变更预览，以及未阅数量不符/卖超自动弹窗提醒与「已知晓，标红保留（不再重复弹窗）」闭环。 |
| `tests/test_cost_reconciliation.py` | `COST-08` / `COST-05` 后端回归：覆盖全部核销状态流转、差异指纹确认与变更重弹、对齐后自动恢复、对 v1 快照/工作簿与 V2 毛利/账面库存零字节零数值污染、并发 CAS 409 与坏文件拒写，以及同口径合同价偏差百分比与报价归档导出兼容。 |
| `frontend/tests/cost-stock-invoicing.spec.ts` | `COST-08` / `COST-05` 前端组件回归：覆盖首次异常弹窗、确认指纹标红不重复弹窗、对齐销项恢复、`v1` 快照带入草稿、`409` 保草稿不重放、`503` 未知写锁定查询、`CompanyCostsV2` 按需懒挂载及 `CostQuote` 合同价偏差百分比展示。 |

联动修改：`src/invoice_hub/services/cost_pricing.py`（`normalize_contract_reference` 与同口径偏差百分比 `COST-05`）、`src/invoice_hub/services/company_costs.py`（组合 `self.stock_invoicing` 并在报价请求透传可选 `contract_reference`）、`src/invoice_hub/services/cost_records.py`（归档预览透传 `contract_reference`）、`src/invoice_hub/api/routes/costs.py`（挂载 4 个 `/stock-invoicing*` 路由）、`frontend/src/api/costV2.ts`、`frontend/src/components/CompanyCostsV2.vue`、`frontend/src/components/CostQuote.vue`、`scripts/dev/cost_v2_e2e.mjs` 与构建产物 `web/static/app/`。

## 2026-12-01 长列表底部常驻横向滚动条

| 文件 | 职责与联动 |
|---|---|
| `frontend/src/stickyHScroll.ts` | 工作区常驻吸底横向滚动条纯几何引擎：`computeDockedScrollbars`、`computeThumbMetrics`、`computeClipRect`、`findTopmostVisibleModal`；自动识别横向溢出且真实底边仍在可视滚动区下方的表格容器，计算与 `.selection-bar` / 右侧抽屉 / `WsModal` 的避让和滚底交接阈值。 |
| `frontend/src/components/StickyHorizontalScrollbars.vue` | 挂载于 `App.vue` 的全局常驻横向滚动条组件（Teleport 至 `body`）：以捕获阶段 `scroll`、`ResizeObserver` 与过滤自身节点的 `MutationObserver` 同步状态，支持拖拽滑块、点击轨道跳转、左右步进、键盘导航及横向滚轮（不劫持纵向滚轮），列表滚动到底时自动隐藏。 |
| `frontend/tests/sticky-hscroll.spec.ts` | 常驻横向滚动条 Vitest 回归：覆盖滑块比例/最小宽度、滚底自动隐藏、无溢出/禁用跳过、勾选条避让、右侧抽屉裁切、弹窗隔离、双列并排独立同步、步进/键盘/滚轮/原生滚动双向同步。 |

联动修改：`frontend/src/App.vue`、`frontend/src/prototype.css`（新增 `--ws-hscroll-*` 浅深令牌与表格原生滚动条匹配样式）、构建产物 `web/static/app/`；经典页面 `web/static/js/common.js::bindStickyHorizontalScrollbars`（`?v=20261201-sticky-hscroll-1`）、`web/static/css/app.css`（`?v=20261201-sticky-hscroll-1`）、`web/templates/*.html` 与 `tests/test_frontend_contract.py`、`tests/test_file_preview_frontend_contract.py`、`tests/test_invoice_print_frontend_contract.py`。

## 2026-11-26 工作区 Phase 2：跨公司全局检索（WS-11）与文件级增删改查/通用文件视图（WS-12）

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/services/workspace_search.py` | `WorkspaceSearchService`：跨目录/跨公司只读全局检索（多词 AND、购销方/项目/金额/税率/日期/角色筛选，有界截断，绝不扫盘、不建状态目录或切 `watch_dir`）与折叠公司项目索引；组合于 `CompanyViewService.search`。 |
| `src/invoice_hub/services/workspace_files.py` | `WorkspaceFileService`：公司目录文件级 CRUD（嵌套子文件夹有界浏览与符号链接隔离、`create_empty_subdir` 安全建目录、导入冲突预览与 `O_EXCL` 无覆盖二进制流上传、单文件安全改名并迁移 `manual_overrides.json`、跨目录 `preview`/`confirm`/持久化意图日志无覆盖移动与原生回收站删除；非监控发票目录保持只读边界）；组合于 `CompanyViewService.files`。 |
| `src/invoice_hub/api/routes/workspace_search.py` | `WS-11` 路由：`GET /api/v1/workspace/search` 与 `GET /api/v1/workspace/project-index`；经 `api/app.py` 挂载。 |
| `src/invoice_hub/api/routes/workspace_files.py` | `WS-12` 路由：`/api/v1/companies/{company_id}/directories/{key}/files*`（含 `request.stream()` 有界二进制上传、同源写校验与线程池执行）；经 `api/app.py` 挂载。 |
| `frontend/src/components/WorkspaceSearchModal.vue` | 跨公司/跨目录全局搜索弹窗（`WsModal`、`⌘K / Ctrl+K` 与侧栏直达），展示匹配目录、项目与发票，点击命中经 `stores/workspace.ts::locateInDirectory` 打开目标目录并自动带入定位条件。 |
| `frontend/src/components/InvoiceManualEditModal.vue` | 全本地发票目录的左右分栏 10 字段手工核对与修订弹窗（`WS-12` / `WS-17`）：左侧复用 `InvoicePreviewZoomStage` 展示只读原票（PDF/OFD 缩放选字、XML 纯文本），右侧支持 10 项票头字段、任意两项金额自动推算第三项、法定税率采纳提示、原始识别对照、「保存并核对下一张」与一键恢复原始识别；活动监控目录走 `/api/v1/invoices/{key}/manual-fields`，非监控本地目录走公司目录路由且零写源目录。 |
| `frontend/src/components/FileMoveModal.vue` | 跨目录文件移动确认弹窗：支持跨公司/跨目录选目标、冲突策略、`move/preview` 计划核对、`plan_hash` + `confirm: true` 确认执行与失联只读日志查询（`GET .../files/move/{job_id}`）。 |
| `frontend/src/components/WorkspaceFileBrowser.vue` | 通用文件与子文件夹管理视图：面包屑导航、新建子文件夹、拖放与选择文件冲突预览上传、表内搜文件名/扩展名/排序、重命名、跨目录移动与两步确认原生回收站删除；严格按 `can_mutate_existing` 与符号链接标记管控操作。 |
| `tests/test_workspace_search_and_files.py` | `WS-11` / `WS-12` 后端回归：跨公司只读搜索/折叠项目索引不建状态目录、通用文件浏览/符号链接拦截/建目录/无覆盖上传、6 字段手改与重命名/跨目录移动手改迁移、非监控发票目录只读守卫及原生回收站调用。 |
| `frontend/tests/workspace-phase2.spec.ts` | `WS-11` / `WS-12` 前端回归：全局搜索点击定位联动 `DirectoryInvoices`、侧栏折叠项目搜索自动展开与过滤、`DirectoryPanel` 普通资料直出 `WorkspaceFileBrowser`、活动监控目录手改/改名/移动入口及非监控只读隐藏。 |

联动修改：`monitoring/state.py`（`EDITABLE_FIELDS` 扩展至 6 字段）、`services/invoice_list.py`、`services/company_views.py`、`api/app.py`；前端 `api/types.ts`、`stores/workspace.ts`、`App.vue`、`WorkspaceSidebar.vue`、`DirectoryPanel.vue`、`DirectoryInvoices.vue`、`CompanyBankLedger.vue`、`prototype.css` 与构建产物 `web/static/app/`。

## 2026-11-26 工作区 Phase 1：公司级增删改查闭环与单目录深度查询增强

| 文件 | 职责与联动 |
|---|---|
| `frontend/src/components/CompanyDeleteModal.vue` | 公司级双模式移除/删除弹窗（`WsModal`）：默认「仅从工作区清单移除」（零文件改动），可选「移入系统回收站并移出清单」（先走 `/trash-preview` 展示文件/子目录数与不受影响的外部导入目录，勾选确认后带 `plan_hash` 调用 `/trash`，严禁永久删除）。由 `WorkspaceSidebar.vue`、`CompanyPanel.vue`、`CompanySettings.vue` 复用。 |
| `tests/test_company_crud_and_search.py` | Phase 1 后端回归：公司级回收站预览/确认（外部目录不受影响、监控/系统根阻断）、公司根安全硬盘改名与 `manual_overrides.json` 迁移/回滚、自建可选标准子目录与自定义目录、检测顺带发现并导入 `extra_folders`、打开本地目录安全校验，以及单目录深度查询（`workspace`/`party`/`buyer` 多词 AND、空日期不穿透、精确 `Decimal` 金额区间、税率/项目/未打标/多字段排序与经典契约兼容）。 |
| `frontend/tests/workspace-crud-search.spec.ts` | Phase 1 前端回归：`CompanyDeleteModal` 双模式移除与预览勾选回收站、`CompanyCreateForm` 自建勾选标准/自定义子目录与导入 `extra_folders`、`CompanySettings` 根目录重定位与安全硬盘改名、以及 `DirectoryInvoices` 自定义目录角色同步、多词搜索、高级组合筛选、金额排序、一键重置与非监控目录单行只读门禁。 |

联动修改：`services/company_folders.py`、`company_registry.py`、`company_setup.py`、`company_detection.py`、`invoice_list.py`、`company_views.py`、`api/routes/companies.py`、`company_folders.py`、`invoices.py`；前端 `types.ts`、`stores/companies.ts`、`WorkspaceSidebar.vue`、`CompanyPanel.vue`、`CompanySettings.vue`、`CompanyCreateForm.vue`、`DirectoryPanel.vue`、`DirectoryInvoices.vue`、`prototype.css` 与 Vite 构建产物 `web/static/app/`。

## 2026-11-23 服务品目与凭证库存隔离

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/bank/voucher_items.py` | 有界、无链接严格读取来源品目表，携带目录身份/原字节供生成前后复核；精确确认非库存科目，冲突留待补。 |
| `src/invoice_hub/bank/vouchers.py` | 按类型/别名先分组再生成，服务与库存数量、历史更正、销项成本隔离；零税额票不生成零金额税额行。 |
| `src/invoice_hub/services/company_views.py`、`company_vouchers.py` | 将公司完整代际明细与同来源状态路径一起传给共用生成及改记入期入口。 |
| `tests/test_voucher_item_types.py` | 混合票、两入口对照、确认/冲突、审核导出、销项/历史、旧档案、坏状态、来源/目录替换和 API 改记入期回归。 |

## 2026-11-22 合成浏览器门禁

| 文件 | 职责与联动 |
|---|---|
| `scripts/dev/browser_e2e.mjs` | 三组顺序运行、独立重复、指定断言的故障检出和总结果；从 frontend 的 test:e2e 调用。 |
| `scripts/dev/browser_e2e_support.mjs` | 固定来源模块解析、临时合成根、隔离环境、真实浏览器/CDP、trace/失败诊断、信号与子进程清理。 |
| `scripts/dev/classic_home_fixture.py` | 104 条合成记录、真实投影、单次 503/迟到响应/SSE 控制与显式 JS 故障；仅开发 app。 |
| `scripts/dev/classic_home_e2e.mjs` | 经典首页分页/同票合计、局部行/焦点/滚动、目录草稿、失败/迟到/空态和皮肤资源检查。 |
| `requirements/browser-linux-x64-py314.lock` | Linux x64/CPython 3.14 浏览器 CI 运行依赖与轮子哈希，不作为正式发行输入。 |
| `tests/test_browser_e2e.py` | 夹具配置/原票隔离、真实分页、一次失败后恢复、故障 JS 不进入生产资源。 |
| `docs/BROWSER_E2E.md` | 依赖、执行参数、诊断/清理与本机/远端验收边界。 |

既有 P3/成本脚本复用共享支持，Python 夹具支持父进程持有的空临时根；`frontend/package.json`/pnpm 锁仅增加精确 Playwright 开发依赖和 test:e2e；CI 新增 Linux 作业，合成输出由 `.gitignore` 隔离。`page-index.js`/首页资源版本与前端契约同步。

## 2026-11-21 成本 V2 服务与价格提示

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/services/cost_item_types.py` | 公司进销品名读取、类型/服务归类预览与确认；沿原品目表保存和 profile 同步锁，拒坏状态、迟到确认与矛盾别名类型。 |
| `frontend/src/components/CostItemTypes.vue` | 服务成本中的归类 WsModal；来源版本、别名组联动、变更预览与未知结果只读查询。 |
| `tests/test_cost_v2_completion.py` | 服务同月双项目/跨月/零与缺失、来源过期、归类坏状态/快照保护及只读价格证据。 |
| `frontend/tests/cost-v2-completion.spec.ts` | 服务金额/来源、提示样本、未知归类不重放与过期草稿保护。 |
| `scripts/dev/cost_v2_fixture.py` | 临时合成进销/项目与真实 FastAPI，归档成功后一次503故障注入，不读取本机配置。 |
| `scripts/dev/cost_v2_e2e.mjs` | Chromium 归类/毛利/提示/报价→归档→查询→下载，XLSX金额与当前资源哈希、浅深/390/no_skin验证；可启动 Chrome 或接外部 CDP。 |

联动 `cost_reports.py`、`cost_analysis.py`、成本路由、`CostAnalysis.vue`、`CostServiceCosts.vue` 与经典 `page-costs.js`/`costs.html` 的服务类型选项；未新增人工状态文件。

## 2026-11-21 成本 V2 前端工作台

| 文件 | 职责与联动 |
|---|---|
| `frontend/src/api/costV2.ts` | V2 类型、规则标签、十进制校验与内存附件下载；所有成本 V2 组件共用。 |
| `frontend/src/components/CompanyCostsV2.vue` | 公司成本 V2 容器：计划开票日、快照读取（迟到响应丢弃）、五入口、八个经营工具与 `saved` 重读信号；由 `WorkspaceModule` 成本模块挂载。 |
| `frontend/src/components/CostQuote.vue` | 定价助手：客户/品目/数量/税率/阶梯金额/市场依据→报价、代入式与分位合计，报价归档预览确认及未知结果查询。 |
| `frontend/src/components/CostItems.vue` | 品目总览与新旧对照：v1/V2 差额、旧加价率转规则或不沿用的预览确认、V2 开票参考对照导出。 |
| `frontend/src/components/CostRules.vue` | 规则草稿编辑（六类、取整、阶梯、税率/毛利/特殊计税）、全量试算对照与确认保存；不发送迁移清单。 |
| `frontend/src/components/CostAnalysis.vue` | 毛利四维分析与价格监控；未知成本显示待核对，暂计月与服务成本单列。 |
| `frontend/src/components/CostInventorySetup.vue` | 库存科目对照/期初/读回月份编辑、预览确认，账面核对差额展示。 |
| `frontend/src/components/CostRecords.vue` | 归档记录列表、详情与按 content_hash 导出。 |
| `frontend/src/components/CostServiceCosts.vue` | 服务成本人工录入、变更预览与确认保存。 |
| `frontend/tests/cost-v2.spec.ts`、`frontend/tests/cost-v2-tabs.spec.ts` | 组件契约：确认体与 preview_hash、迁移清单并集、409 不重放、未知锁、未知值不补零、迟到公司响应丢弃。 |

## 2026-11-21 成本核对、归档与分析

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/bank/stock_mapping.py` | 显式库存对照/期初/读回声明校验、账套语义绑定、科目解析与账面余额；V2、进销存、CLI/草稿共用。 |
| `src/invoice_hub/services/cost_inventory.py` | 设置读取、预览确认保存与月末差额；配置写入与草稿共锁，缺覆盖/基线/单位或重复分录待核对。 |
| `src/invoice_hub/services/cost_records.py` | 报价/试算快照预览、确认归档、分页/详情、原请求重放与公司绑定；历史读取不依赖实时来源。 |
| `src/invoice_hub/services/cost_service_costs.py` | 用户明确月份/项目/金额/来源的服务成本校验及预览确认保存，不推算工资或自动分摊。 |
| `src/invoice_hub/services/cost_reports.py` | 货物毛利四维汇总、累计分位分摊与来源追溯，服务成本单列；价格波动/低毛利/成本与票面税率设置诊断。 |
| `src/invoice_hub/services/cost_export.py` | 已确认归档的内存 XLSX，报价/规则/市场依据/版本/试算对照，以文本保留金额并防公式注入。 |
| `tests/test_cost_v2_extensions.py` | 合成 HTTP 及共享草稿核心：差额/覆盖/重叠/重绑、归档重放/坏文件/并发、服务成本、分位守恒、暂计日期与 XLSX。 |

联动原 `company_costs.py`、`company_inventory.py`、`company_views.py`、`bank/vouchers.py`、`api/routes/costs.py`；人工文件 `库存科目对照.json`、`成本报价记录.json`、`服务成本归集.json` 仅存公司根目录，不进入公开树、monitor 代际或 SQLite 发票库。旧 v1 工作簿不改版，历史日期段落保留当时状态。

## 2026-11-20 成本 V2 第二批规则

沿用下方四个工程入口及两项测试模块，未增删文件。`cost_pricing.py` 负责六类规则（含分档校验、市场依据/日期、取整底线），`company_costs.py` 将报价上下文交给同一纯引擎，原 preview/save 保护继续覆盖新增输入。市场依据没有独立文件或网络采集器；归档与前端仍见 COST-06。

## 2026-11-19 成本 V2 首批后端

| 文件 | 职责与边界 |
|---|---|
| `src/invoice_hub/services/cost_pricing.py` | 无 I/O 的 Decimal 规则校验、优先级/期间选择、四类报价、取整/毛利提示与解释。 |
| `src/invoice_hub/services/company_costs.py` | 登记公司双侧完整投影、品类库存成本、最近/历史进价、只读试算与独立人工规则的版本/确认保存；不改 v1 工作簿/快照。 |
| `src/invoice_hub/api/routes/costs.py` | 保留旧成本接口，新增公司 V2 GET/quote/rules preview/PUT；线程池、有界同源 JSON 与错误响应。 |
| `src/invoice_hub/projections/costs.py` | 新增 read_pricing_inputs 绑定同一代际并只读兼容状态，其余原契约保留。 |
| `tests/test_cost_pricing.py`、`tests/test_company_costs.py` | 手算、期间与层级、历史税务、低价/高价滚动、旧快照、无写入、并发/重放/坏文件/目录/链接/来源变化及 v1 相邻回归。 |

用户人工规则仅在本公司成本目录的 `成本定价规则.json`，不进入公开树、运行态 SQLite 或 monitor 代际。设计当前实现/后续页面范围见 [V2 设计](../COST_ANALYSIS_V2_DESIGN.md)；接口、数据与最低测试见相应地图。

## 2026-11-19 应用内反馈与技术详情

| 文件 | 职责与联动 |
| --- | --- |
| `src/invoice_hub/services/feedback.py` | 环境白名单、私有反馈回执任务、HTTPS 中转、重复保护与未知只查询 |
| `src/invoice_hub/api/routes/feedback.py` | 本机反馈配置 / 有界同源提交 / 回执查询，由 app 工厂独立组装 |
| `frontend/src/components/FeedbackDialog.vue` | WsModal 表单、预览、公开确认、缺配置与未知结果、复制及草稿保留 |
| `frontend/tests/feedback.spec.ts` | 反馈表单、隐私选项、拒绝恢复、未知查询和草稿回归 |
| `tests/test_feedback.py` | 合成本机—中转—模拟 GitHub 协议、持久回执、隐私、重复/并发/限流与 API |
| `integrations/feedback-relay/relay.py` | 独立部署的 GitHub Issue 中转，固定仓库、服务端凭据、持久幂等回执与有界限流；不随产品启动 |
| `integrations/feedback-relay/requirements.txt` | 独立中转所用的精确 Python 依赖 |
| `integrations/feedback-relay/README.md` | HTTPS / secret / 数据库 / 代理与上线说明 |
| `docs/FEEDBACK_DESIGN.md` | 反馈范围、接口、隐私、失败恢复、部署边界与验收 |

现有 App 通过受校验的设置 frame 导航打开反馈对话框；`page-settings.js` 将四项构建身份移入默认折叠的技术详情，`workspace-embed.js` 只交接打开动作。构建产物仍由 Vite 生成，无业务资料或凭据进入前端。

## 2026-11-19 WS-02 候选选择与 WS-05 工资计提

| 文件 | 职责 |
| --- | --- |
| `src/invoice_hub/bank/salary.py` | 有界只值工资表解析、明确期间/扣款核对、已确认工资结构与科目分组合计；不猜费率或执行公式 |
| `src/invoice_hub/services/company_salary.py` | 公司工资候选、默认脱敏、来源身份与 SHA 确认、共享 revision/CAS、取消及生成前原表复核 |
| `frontend/src/components/CompanySalary.vue` | 工资来源选择、50 行分页、脱敏/显式显示、费用科目确认、取消与未知保存查询；由 CompanyPayroll 组合 |
| `tests/test_company_salary.py` | 合成工资解析、来源失效、并发 CAS、同源、坏数据保留及页面/CLI 计提一致性 |
| `frontend/tests/company-salary.spec.ts` | 候选确认、冲突/未知结果、公司切换、共享 revision、分页与未来月保护 |

`company_detection.py` 与 `CompanyCreateForm.vue` 扩展既有登记检测表，展示安全直接子目录候选，选择纳入原 plan_hash；`company_workspace.py` 增工资 GET/PUT，`bank/vouchers.py` 共用工资确认数据生成应发计提。

## 2026-12-03 服务器来源完整代际绑定（BE-P3-02）

| 文件 | 职责与消费 |
|---|---|
| `src/invoice_hub/services/source_binding.py` | 绑定结构、公司只读代际数据与统一远程操作错误。来源查询由 `api/app.py` 注入 `CompanyViewService`。 |
| `src/invoice_hub/services/sources.py` / `source_worker.py` | 根内范围计划与 CAS、完整代际绑定指针、原票条目标识与成本校验证据。公司读模型不暴露对象路径。 |
| `src/invoice_hub/services/company_costs.py` / `cost_reconciliation.py` | 复用成本参考与库存计算，在公司根目录独立保存绑定版本对应的定价与预估。 |
| `frontend/src/components/ServerSourcesPanel.vue` / `CompanyDirectories.vue` / `DirectoryPanel.vue` / `WorkspaceSidebar.vue` | 绑定范围设置、预演后提交与未知结果查询、公司目录只读状态、核验时间及侧栏操作限制。静态资源由 Vite 生成到 `web/static/app/`。 |
| `tests/test_source_bindings.py` | 合成共享和本地逐字段对照、绑定冲突、零写回、断连、预算与人工状态边界。 |

## 2026-11-19 WS-06—09 文件与职责

| 文件 | 职责 |
| --- | --- |
| `src/invoice_hub/services/company_opening.py` | 严格只读科目/往来期初及科目发生额，不写账套 |
| `src/invoice_hub/storage/parse_cache.py` | 原始解析 SQLite、元数据/强 hash/版本失效、孤儿/旧版本/LRU 与损坏隔离文件容量治理（ENG-09）及完整扫描 |
| `src/invoice_hub/storage/generations.py` | 普通+成本完整代际、manifest、兼容导出回执、中断恢复与读锁固定/LRU 代际回收（ENG-09） |
| `src/invoice_hub/projections/incremental.py` | 源/手改前后复核，组合 summary/cost 候选发布并在发布后清理解析缓存 |
| `src/invoice_hub/storage/source_adapters/__init__.py` | 只读挂载共享适配、系统已挂载共享卷发现及可移植路径/文件边界 |
| `src/invoice_hub/storage/source_adapters/sftp.py` | 固定 OpenSSH SFTP v3、指纹和只读操作。按来源认证方式使用 SSH Agent、askpass 或受限临时私钥 |
| `src/invoice_hub/storage/source_cache.py` | 原始副本预算、LRU 自动回收与活动预览租约保护、孤儿/中断残留与旧汇总代际回收（ENG-09） |
| `src/invoice_hub/storage/source_adapters/__init__.py` | 只读挂载适配与 BE-P3-03 可选 `ChangeCursorProtocol`；标准挂载/SFTP 不声明游标 |
| `src/invoice_hub/storage/source_journal.py` | 有界分页/连续性校验、按稳定文件身份折叠并持久记录候选事件回执；不决定已提交游标 |
| `src/invoice_hub/extraction/ocr_client.py` | PaddleOCR 官方 API / 自建 HTTP 客户端、内容哈希 SQLite 结果缓存与发票算术/税率严格校验（OCR-01） |
| `tests/test_cache_governance.py` | ENG-09 完整代际、ParseCache 与服务器来源缓存 LRU/租约保护/中断恢复回归 |
| `tests/test_source_change_cursor.py` | 合成日志适配器经真实 spawn worker，守护首轮闭合、续接无枚举、范围投影与权限、幂等回执/失效回退和替换前后进程中断 |
| `tests/test_ocr_paddle.py` | OCR-01 PaddleOCR 官方/自建、密钥隔离、哈希缓存、字段校验、错误诊断与社保截图识别测试 |
| `src/invoice_hub/services/source_worker.py` | spawn 来源 I/O、单/批量下载与按目录范围的只读票头/成本汇总（混合目录容错、跳过 `._*`）；有游标时构建尚未发布的目录与汇总候选 |
| `src/invoice_hub/services/sources.py` | 独立 SourceProfile、凭据句柄事务、按目录汇总、筛选/排序/分页、勾选合计拆组与预览续租；游标来源的 `snapshot.json` 原子发布目录、汇总与同步点 |
| `src/invoice_hub/api/routes/sources.py` | 来源 API、已挂载共享枚举、同源写入与原生 picker 门禁，不透明条目授权 |
| `frontend/src/stores/sources.ts` | 服务器来源共享 Pinia 状态（收藏列表、宿主凭据/游标能力、挂载卷发现、两步设置预演确认 `saveSourceSettingsWithPreview`、SFTP 凭据 `PUT/DELETE` 与输入校验、任务同步通知） |
| `frontend/src/components/SourceCredentialEditor.vue` | 共享 SFTP 只写认证凭据管理组件（SSH Agent / 系统凭据密码 / 私钥模式切换、只写表单提交/切换/卸载立即清空、503 凭据库不可用与 409/未知响应只读重查锁定） |
| `frontend/src/components/SourceBindingStatus.vue` | 共享服务器只读状态徽标条（快照新鲜度/离线沿用、变更游标 vs 目录轻量核对能力、`last_verified_at` 及分模块只读已接/未接入清单） |
| `frontend/src/components/ServerConnectModal.vue` | 独立 `WsModal` 服务器连接弹窗（SMB 挂载共享自动发现/收藏、SFTP 连接定义与能力提示；自身不提供密码输入，保存后引导到凭据面板） |
| `frontend/src/components/ServerSourcesPanel.vue` | 右侧轻量文件浏览与单文件标签预览栏、按目录增量汇总、`auth_required` 突出凭据引导、`SourceBindingStatus` 与一键打开主工作区入口 |
| `frontend/src/components/ServerDirectoryPanel.vue` | 主工作区只读服务器目录标签（原生 4 KPI、多维筛选排序分页、显示列自定义、游标能力/最后核验时间展示、TSV 复制、勾选与批量预览编排） |
| `frontend/src/components/ServerSelectionBar.vue` | 服务器只读勾选操作条与宽弹窗「合计详情」（同票去重金额 + 成本明细拆组，无写操作） |
| `frontend/src/components/ServerPreviewDrawer.vue` | 来源隔离的多文件原票预览抽屉（100 文件分组、缩略图、XML 纯文本、闲置续租与关闭释放租约） |
| `frontend/tests/server-sources.spec.ts` | 来源面板、连接弹窗、主工作区视图、筛选/勾选合计/批量预览与只读边界测试 |
| `tests/test_company_opening.py` | 期初结构、损坏保留、历史购入身份与预付款边界 |
| `tests/test_workspace_prototype_ledger.py` | 直接执行原型纯生成器，逐月票面/流水/抵扣及库存对照 |
| `tests/test_incremental_projections.py` | 10,000 文件差分、强校验、失败代际、导出恢复 |
| `tests/test_server_sources.py` | 挂载合成源、取消/重启、隔离/预览/HTTP、失败不发布 |
| `tests/test_sftp_source.py` | SFTP 合成 wire、只读标志、固定命令、坏包与源版本边界 |

已有 `DirectoryInvoices.vue` 扩展非监控勾选；`CompanyLedger.vue` 消费显式科目期初；App/WorkspaceSidebar 挂载右栏；`web/static/app/` 仅 Vite 生成。monitor 与手动重建共用 incremental；invoice_list/costs/documents/company_views/company_vouchers/app_state 读取完整代际，`file_preview.release_job` 仅释放对应 job。离线 CLI 显式 CSV 和 dossier 的兼容产物索引不扩展任意路径权限。

## 2026-11-19 WS 后端收尾衔接

`services/company_files.py` 增共享 `DRAFT_WRITE_LOCK`，由 `company_payroll.save_confirmed` 与 `company_vouchers` 共用；社保申报文件读写复用同文件的 `read_relative/write_state`，守护仍在 `tests/test_company_payroll.py`（含并发 / 嵌套损坏 / 路径 / 原子拒绝）。`company_tax.get` 的连续未解状态及查询窗口不变性由 `tests/test_workspace_p2.py` 覆盖。本轮没有新增、移动或删除工程文件。

## 2026-11-17 P3 文件与衔接

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/services/company_bank_recognition.py` | 每请求 spawn 可终止识别子进程，最多 32 个冷文件/5 秒；由版式服务签名缓存，超时待处理不缓存 |
| `src/invoice_hub/services/company_voucher_rows.py` | 已有凭证内分录增删、保留来源与其它表、清理新增行的旧槽位；公式/合并审核表拒绝结构编辑 |
| `src/invoice_hub/services/company_tax_rules.py` | 附加税/印花税候选来源与 Decimal 独立审查样例；未签署、不接实时金额计算 |
| `scripts/dev/workspace_p3_fixture.py` | 临时合成公司、独立配置与真实 FastAPI，不读本机配置；关闭后清理 |
| `scripts/dev/workspace_p3_e2e.mjs` | 本机启动 Chrome 或经 `P3_E2E_CDP` 连接外部 Chrome，跑映射保存/断链、凭证增删保存重读、税费展开、浅深窄屏与恢复入口，关闭浏览器和夹具 |
| `tests/test_workspace_p3.py` | 银行账号/页脚/缓存/上限/CLI与自定义映射、结构编辑原子拒绝/证据、税务签署门禁 |
| `frontend/tests/workspace-p3.spec.ts` | 固定账号重验、结构保存未知结果锁定、库存/社保/税费消费 |

现有 `bank/layouts.py` 增固定账号与简单整表页脚；`bank/workpaper.py` 共用无链接字节快照与目录上限，`bank/__main__.py` 增 --company，`bank/vouchers.py` 及 `company_views.py`/`company_vouchers.py` 传公司版式/映射。`BankLayouts.vue`、`CompanyVouchers.vue`、`CompanyInventoryResult.vue`、`CompanyCompare.vue`、`CompanyPayroll.vue`、`CompanyTax.vue`、`WorkspaceModule.vue` 与 Vite 产物同步；经典做账 frame 首次实际访问才挂载。

## 2026-11-17 P2 文件与衔接

| 文件 | 职责与消费者 |
|---|---|
| `src/invoice_hub/api/routes/company_workspace.py` | 公司银行档案/预览/保存与税费查询/录入，同源写校验、线程池 IO，由 app 组合 |
| `src/invoice_hub/services/company_files.py` | 公司根内有界无链接读取、版本校验、目录身份约束的原子 JSON 替换 |
| `src/invoice_hub/services/company_bank_layouts.py` | 不透明文件引用、预览计划、公司银行版式档案与公司读取器适配 |
| `src/invoice_hub/bank/layouts.py` | CSV/XLSX/文字 PDF 表格、显式列映射、正倒序/方向余额链、标准 BankStatement |
| `src/invoice_hub/services/company_tax.py` | 独立分月税费记录、普通一般计税手工假设、同源解释与未知阻断 |
| `frontend/src/components/BankLayouts.vue` | 银行目录映射弹窗、原始行样例、断点、冲突与未知保存查询 |
| `frontend/src/components/CompanyTax.vue` | 总览增值税汇总、做账税费表、申报/缴纳编辑与手工假设 |
| `tests/test_workspace_p2.py` | 合成计数/往来字段/方向/文件身份/revision/税额与留抵契约 |
| `frontend/tests/workspace-p2.spec.ts` | 标签计数、服务端胶囊、映射重校验、税费 null 与未知写只查询 |

修改衔接：`company_views.py` 组合版式读取器与税费服务；`company_bank.py` 缓存包含版式字节哈希；`company_settlement.py` 返回匹配/项目字段；`InvoiceTagsEditor.vue`、`OverviewDocuments.vue`、`CompanyOverview.vue`、`DirectoryPanel.vue`、`WorkspaceModule.vue` 消费。公司根新增私有运行资料 `银行版式.json`、`税费记录.json`，不进入源码或测试静态夹具。`web/static/app/` 由前端构建生成。

## 2026-11-17 工作区 P1 新文件

| 文件 | 职责与守护 |
|---|---|
| `src/invoice_hub/services/company_detection.py` | 资料夹检测、格式预览、已登记映射、流水及抵扣月份检查、目录身份哈希、勾选空目录补建和持久登记回执。与 `company_registry.py`、`company_folders.py` 共用 `dossier.py` 的内部目录清单。见 `tests/test_api_companies.py`、`tests/test_company_setup.py`。 |
| `src/invoice_hub/services/company_export_jobs.py` | 正式导出前意图落盘与按request_id查询；不重放未知结果，预览无副作用；`tests/test_company_vouchers.py`覆盖。 |
| `frontend/tests/workspace-p1.spec.ts` | B2登记中断、B4选月/导出中断只查询、B6嵌入只读与回退显示。 |

现有 `company_vouchers.py` / `jierui.py` 增期间索引与dry_run；`invoice_list.py` / `company_views.py` 增同票Decimal统计及公司期间税务查询；所有成本/monitor构造点传公司开具来源，`tests/test_summary_and_costs.py`守护旧来源缓存失效。


## 2026-11-16 工作区原型复刻（进行中）新增文件

| 文件 | 职责与关联 |
|---|---|
| `frontend/src/prototype.css` | 以 `docs/design/workspace-sidebar-prototype.html` 为视觉基线的共享覆盖与明暗变量（`--ws-primary-*`、`--ws-inverse-*`、`--ws-scrim`）；`main.ts` 在 `styles.css` 之后引入 |
| `frontend/src/icons.ts`、`frontend/src/components/WorkspaceIcon.vue` | 原型 SVG 路径表与只渲染打包内路径的图标组件，供模块列、侧栏、标签与总览使用 |
| `frontend/src/components/CompanyOverview.vue` | 公司连续总览：账簿 / 项目汇总只显示服务端合计，期间切换共用一个范围；税费测算与申报显示未接入 |
| `frontend/src/components/OverviewDocuments.vue` | 总览原始凭证墙：进入视口后才读取发票 / 银行流水比较结果，沿用其预览凭据与明细抽屉 |
| `frontend/src/components/WorkspaceModule.vue` | 模块独立选择与公司上下文；设置全量挂载原生 `WorkspaceSettings.vue`（零 `iframe`），做账复用 Vue 凭证 / 工资 / 库存，成本按公司挂载五入口工作台，独立经典成本页仍限活动目录 |
| `frontend/src/components/WsModal.vue` | 原型对话框（640 / 宽 1100px、标题栏 + ×、Esc、html+body 滚动锁计数、焦点归还、`open` 允许内容常驻）；临时识别、添加公司、导出凭证与关机确认共用 |
| `frontend/src/components/ShutdownDialog.vue` | 外壳关机确认：读取关闭偏好、二选一与“记住”、单次 `POST /api/v1/server/shutdown`，失败只提示由用户重试；桌面宿主托管后端时禁用 |
| `frontend/src/toast.ts` | 原型底部提示条（2.4 秒自动消失），只用于成功 / 中性反馈；App 渲染 |
| `docs/design/WORKSPACE_UI_STANDARD.md` | 工作区前端设计硬性标准：令牌、排版、布局、组件、交互状态、深色 / 窄屏与验收清单；新前端必须遵守 |
| `docs/WORKSPACE_PROTOTYPE_BACKEND_SPEC.md` | 原型后端缺口开发方向（B1—B8：目录统计、资料夹预检测、标签计数、做账期间索引与导出预览、凭证墙对流水、成本按公司身份、银行版式、增值税申报），交给 Codex 实施 |
| `docs/POST_V1_BACKEND_CODEX_SPEC.md` | v1.0.0 后后端分阶段 Codex 开工规格（Wave A–D：`BE-P2-01` 至 `BE-P5B-05`），写明实时基线边界、AppState 薄组装根与双锁 CAS 铁律、模块落点、接口契约与最低验收 |
| `frontend/src/components/MonthPicker.vue` | 年份 + 12 月弹层，保留原生 `type=month` 输入的标签与边界 |

## 2026-11-16 WS-03 / WS-04 新增文件

| 文件 | 职责与关联 |
|---|---|
| `src/invoice_hub/services/company_compare_details.py` | 从既有比较结果生成汇总卡片与行明细，`CompanyViewService.compare` 调用 |
| `src/invoice_hub/services/company_receipts.py` | 公司银行回单只读目录发现、匹配与公司 / 文件绑定的 PNG 预览；companies routes 接入 |
| `frontend/src/api/preview.ts` | 按后端发票 / 回单凭据选择固定预览 API，供 SourcePreview 和 CompareThumbnail 共用 |
| `frontend/src/components/CompareGallery.vue` | 比较与同号页六项分页凭证墙、明细和大图联动 |
| `frontend/src/components/CompareThumbnail.vue` | 有界预览 job、页缩略图 / XML 占位、可见性续租与迟到请求保护 |
| `tests/test_company_receipts.py` | 合成回单 PDF → 匹配 → PNG 与凭据、跨公司、替换、链接、同名和竞态保护 |
| `frontend/tests/compare-gallery.spec.ts` | 分页、监控权限、回单对应页、隐藏停租和迟到结果 |

经典首页新增项目列，公共 `app.css` 资源版本为 `20261116-project-column`；`page-index.js` 资源版本为 `20261116-workspace-projects`，详情页保持 `20261009-selection-6`。项目与往来集成回归扩展既有 `test_company_projects.py`、`test_company_settlement.py`；构建产物由 Vite 生成。

## 未来设计文件：WS-08 / WS-09（2026-11-16）

| 文件 | 职责与边界 |
|---|---|
| `docs/SERVER_CONNECTION_AND_CACHE_DESIGN.md` | SSH/SMB 路线、远程来源、缓存/投影/预览与异常恢复提案；无生产实现承诺。 |
| `docs/design/server-connection-prototype.js` | 合成配置、打开右侧文件列表、当前目录名标签/下拉子目录/面包屑与范围汇总、边界内放大还原、游标/核对与断连恢复；不创建独立服务器公司树或全屏控件，保留原模块；固定示例缓存可跨页面重载，自填配置仅会话保存，无网络或业务 IO。 |
| `docs/design/workspace-sidebar-prototype.html` | 仅新增上述脚本引用，原模块代码保留；进入已有原型侧栏“服务器链接（试验版）”。 |

设计入口：[WS-08/09](../PRODUCT_BACKLOG.md#ws-08)。此处不把设计中的拟议服务目录视作已存在工程文件。

## 2026-11-14 WS-02 目录保护与工作区外观隔离

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/services/company_directory_guard.py` | 只读 lstat 前缀快照、设备 / inode 身份与逐层空目录创建；拒绝符号链接 / junction / 父路径文件，供公司清单补建与 setup 登记复核使用。 |
| `tests/test_company_directory_guards.py` | 合成根 / 父 / 叶同名替换、根内链接、文件父路径、junction、共享上级补建、执行中替换与嵌套清单损坏保护。 |

`company_setup.py` 同时增加日志 binding / 时间戳 / 签名验证和登记前已创建目录复核。`api/workspace.py` 集中维护可恢复的两款皮肤隔离名单，首屏注入策略；`frontend/src/appearance.ts` 与 `web/static/js/common.js` 在每次读回执行，单独经典页面不注入隔离策略。公共脚本引用版本与构建产物同步更新，原皮肤资产保留。

## 2026-11-14 工作区模块桥（WS-01 第五阶段）

| 文件 | 职责与关联 |
|---|---|
| `src/invoice_hub/api/workspace.py` | 固定经典页面在 `workspace_embed=1` 时注入嵌入布局与页面桥；经 `api/app.py::render_page` 及做账专用模板包装，不新增 API 或业务规则。 |
| `web/static/js/workspace-embed.js` | 同源 / parent window / view token 消息校验，模块导航交接、皮肤 / 恢复同步；隐藏时暂停 SSE transport，恢复仍调用原控制器的事件监听。 |
| `web/static/css/workspace-embed.css` | 嵌入页面只调整顶栏与外边距，复用原表格和皮肤。 |
| `tests/workspace_embed.test.cjs` | SSE 暂停 / 恢复与监听保留、消息来源拒绝、皮肤迟到与失败恢复、模块 / 详情导航。 |

## 2026-10-09 勾选工作流文件

| 文件 | 职责与联动 |
|---|---|
| `src/invoice_hub/platform/trash.py` | macOS Foundation / Windows IFileOperation 原生回收站适配；永久删除保护，无新增依赖 |
| `src/invoice_hub/services/invoice_trash.py` | 确认计划、源签名、逐文件持久意图与结果、幂等查询；由 AppState 活动目录锁及同步锁编排 |
| `web/static/css/selection-workflow.css` | 首页筛选、来源 disclosure、删除确认与详情返回；index/detail 模板共同加载 |
| `tests/test_selection_workflow.py` | 删除确认/部分失败/重启/失效/锁/COM契约、来源税率归属及详情身份测试 |
| `tests/selection_workflow.test.cjs` | 7003项预览、100项名称窗口、迟到响应、筛选口径及不重复删除测试 |

现有 API/app_state/cost_analysis 联动 page-index.js/page-detail.js 与 index/detail 模板。确认日志仅在包外运行态，不能进入源目录或打包输入。首页和详情的新资源版本为 `20261009-selection-6`，成本与单据继续 `20261009-progressive-3`。


## 2026-10-09 临时识别文件关系

- `src/invoice_hub/services/temporary_recognition.py`：独立子进程识别、源签名/内容校验、可重建会话缓存与设置。
- `src/invoice_hub/api/temporary_recognition.py`：选择、拖入登记、会话、重命名、删除和设置路由，由 `api/app.py` 注册并关闭 worker。
- `web/templates/temporary_recognition.html`、`web/static/css/temporary-recognition.css`、`web/static/js/temporary-recognition.js`：首页弹窗、排序、历史、表格及设置页控制器。
- `tests/test_temporary_recognition.py`、`tests/temporary_recognition.test.cjs`：独立来源、顺序、失效、重启、渐进进度、选择器和迟到响应回归。
- 原生链联动 `platform/native_dialogs.py`、`platform/windows.py`、`platform/host_rpc.py` 与 `src-tauri/src/host_rpc.rs`、`src-tauri/src/main.rs`；不新增外部依赖。


## 2026-10-09 渐进读取文件关系

| 文件 | 职责与关系 |
|---|---|
| `src/invoice_hub/storage/read_views.py` | `ReadViews` 保存成本四标签完整代际；`ProgressiveRows` 追加首次解析的临时批次；供 summary/costs/AppState 使用 |
| `tests/test_progressive_loading.py` | 暂停第二张解析证明首批可见；分页/全量统计/缓存复用/写锁并发/失败临时数据/过期保存/单据按需预览回归 |

`TargetProfile.workspace_dir/read-views.sqlite3` 及 WAL/SHM 仅为可重建读取缓存，不作为发票主存储或发行输入。现有 `document_index.py` 增加成本 CSV 分组内存缓存与阶段性候选发布；三个 page 脚本继续由各自模板加载；成本与单据版本为 `20261009-progressive-3`，首页后续升级为 `20261009-selection-6`。未改变成本三件套所在目录。

## 税务工作台设计文件（2026-09-11）

| 文件 | 职责 | 实现状态与关联 |
|---|---|---|
| `docs/TAX_WORKBENCH_DESIGN.md` | 首页交互、独立公司资料绑定、证据/任务/API 草案与 D0—D5 计划 | 设计提案，不表示拟议工程文件已创建；关联算法规格及合成原型 |
| `docs/TAX_ALGORITHMS_AND_POLICY.md` | Decimal、价税、月度 VAT、附加、印花、季度所得税公式，官方依据和独立预期 | 记录已核对与待补证边界，不是现行生产规则包 |
| `docs/TAX_POLICY_SOURCES_AND_REVIEW.md` | 政策来源分级（A 官方原文 / B 解释与征管口径 / C 线索 / D 视频号自媒体）、四层政策中心、变更流水线、订阅与待办、覆盖声明与漏报保障、版本差异、运营成本与核验签署 | 设计与治理规格；本轮未执行抓取、轮询或外部请求，不新增未核验文号；D5 的前置约束 |
| `docs/TAX_WORKBENCH_VALUE_AND_READINESS.md` | 决策文档：会计痛点、计算器就绪度与草稿定位核查、政策中心价值与护城河、最小可用形态、开发者重新评估清单与停止条件 | 记录当前事实与判断，不是设计规格；结论可被实现推翻，推翻时同步更新本页 |
| `docs/TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md` | [公开知识库与税务工具](../TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md#tax-tools) | 分清现有查询、人工确认提案和后续政策引擎。 |
| `docs/design/tax-calculator-prototype.html` | 小图标/入口位置、紧凑 20 键、预设/自定义税率输入、税种切换/勾选、独立滚动的翻面/结果、资料选择模拟 | 自定义只校验输入并标记待重算；位置偏好仅会话内；选择器不打开真实系统窗口；不进入 `web/` 或包资源清单，无税务运算、业务 IO 或生产 API；图标 ISC 来源参照 `website/assets/LICENSE-lucide` |

## 多公司工作区设计原型（2026-11-01）

| 文件 | 职责 | 实现状态与关联 |
|---|---|---|
| `docs/design/workspace-sidebar-prototype.html` | 左侧模块列（含临时识别、↑ 更新入口）、可拖动调宽的公司 › 项目 / 目录侧栏与右键置顶、悬停全名卡片；目录页保留现有首页发票列表与勾选合计详情、右键标签；`⇄` 比较标签按关系勾稽（进销存、往来、抵扣），类目可点开明细、下方原始文件并排联动；首页标签可全部关闭（空白起始页），其他模块不显示标签并各自缓存对象与滚动位置；公司/项目票面汇总、原始凭证缩略图、缺失子目录创建与新建工作区向导；做账（可编辑凭证、年月小日历选所属期、记账日期、跨期单据、通用凭证导出、库存加权、工资社保、税费）；双击 `hi.` 刷新本页缓存；银行版式识别与余额链 | 合成数据交互原型（服务器演示由独立脚本隔离）：进项、销项、流水、勾选清单由同一份合成账簿派生；不读写真实目录、不进入 `web/` 或包资源清单、无生产 API；仍是单活动监控目录。分阶段落地见 [产品待办 WS-01—06](../PRODUCT_BACKLOG.md#ws-01) 与 [BANK-01](../PRODUCT_BACKLOG.md#bank-01) |

2026-09-08 OFD 预览新增工程文件：

| 文件 | 职责与关系 |
|---|---|
| `src/invoice_hub/services/ofd_rendering.py` | 真实 OFD 页树、ZIP/XML 预检、组件身份/哈希、独立 worker 与 PNG 管道；由 file_preview 调用 |
| `scripts/dev/build_ofd_preview.py` | SHA 锁定输入下载、Java 编译、jlink、组件文件清单和独立 SBOM；无 Maven 构建入口 |
| `tools/ofd-preview/pom.xml` | OFDRW 依赖裁剪来源，供维护者重新解析依赖时对照 |
| `tools/ofd-preview/dependencies.lock.json` | 实际运行 JAR 的坐标、URL、长度、SHA-256 |
| `tools/ofd-preview/toolchains.lock.json` | Windows x64/macOS arm64 JDK 21 原包身份与解包入口 |
| `tools/ofd-preview/NOTICE.md` | 组件与保留依赖许可说明、源码来源；随组件携带 |
| `tools/ofd-preview/LICENSE-OFDRW` | OFDRW 的 Apache-2.0 许可证原文，随组件保留 |
| `tools/ofd-preview/src/main/java/com/invoicehub/ofd/Preview.java` | 只开放单页 PNG、字形/尺寸预检及私有二进制输出 |
| `tools/ofd-preview/src/main/java/org/slf4j/impl/StaticLoggerBinder.java` | 本项目实现的 SLF4J binding，把渲染告警转为失败而不记录发票文字 |
| `tests/ofd_preview_fixture.py` | 原创合成 OFD 页树、中文、金额、线框和测试图像，供单测生成临时文件 |
| `tests/test_ofd_rendering.py` | 结构安全、组件完整性、超时/并发、真实引擎与混选 API 回归 |
| `docs/OFD_PREVIEW.md` | 方案、实验决策、构建命令、容量与未覆盖项 |

生成物 `runtime/components/ofd-preview/`、`runtime/ofd-preview-qa/`、`runtime/ofd-build-cache/` 与 Maven `tools/ofd-preview/target/` 均 ignored。分发时组件位于内嵌 Python 的 `components/ofd-preview/` 并纳入外层 runtime tree/制品哈希；不得将任一平台 runtime 作为源码提交。

2026-09-08：[`v0.3.0-alpha.2` 双平台预览](https://github.com/FallenStudio/InvoiceHub/releases/tag/v0.3.0-alpha.2) 已按所有者确认的验收范围发布。Windows x64 portable ZIP 与 macOS arm64 preview DMG 同源，包含校验和、收据和平台 Python SBOM；Mac 离线核验与实际默认配置验收通过，隔离 HOME 自动烟测仍未通过，未启用安装 updater 或更新 Feed。精确发布身份和限制见[分支与发布记录](../BRANCH_STATUS.md)。


- `docs/BRANCH_STATUS.md` 记录[分支与集成基线](../BRANCH_STATUS.md)，区分提交与本地工作树。

`state_dir/.invoice_monitor_status.lock` 是 `monitoring/state.py` 生成的短状态读写锁，与完整汇总锁分离；仅运行态使用，不作为 daemon 存活真值或发行输入。

| 新增路径 | 职责 |
|---|---|
| `src/invoice_hub/services/document_index.py` | 单据 spawn worker、逐文件缓存与进度；AppState 创建实例，`DocumentService` 调度 |
| `tests/test_document_index.py` | 真实进程停止/恢复、健康并发、变更/删除/隔离、过期身份 |
| `web/static/css/large-lists.css` | 首页/单据分页与加载控件尺寸，兼容皮肤和窄屏 |

运行产物 `runtime/local_state/documents/index/<scope>/files.sqlite3`（含 WAL/SHM）、`inbound.json`、`outbound.json`、`status.json` 只作派生缓存，不进入 Git/Release 或源目录。实际 runtime 随配置解析，Desktop 使用用户运行目录。

> 公共基线：经过审计的单一脱敏根提交及其公开后代；旧私有提交、Tag、包和验证材料不在公开图中。
> 桌面宿主与运行模式见[平台架构](PLATFORM_ARCHITECTURE.md)。历史净化见[执行记录](../release/HISTORY_SANITIZATION_EXECUTION.md)。开发和 internal-alpha 的隔离启动记录只适用于当时样本。
> 本表覆盖当前受版本控制的全部工程文件，包括架构文档与文档契约测试；运行态、投影和本机未跟踪内容只登记生成规则，不使用会随增删文件失真的固定数量。
> 路径是导航键；职责和关系按符号而不是易漂移的行号描述。

新增排障入口：`docs/STARTUP_TROUBLESHOOTING.md`，面向公测的分阶段日志解读、单次 browser/desktop 参数与尚未发布/验收边界。

## 1. 如何阅读文件关系

2026-09-07 既有 Desktop 功能整合新增文件导航：

| 文件 | 职责与关系 |
| --- | --- |
| `src/invoice_hub/services/app_icons.py` | 四款内置图标、默认值和运行态保存，由 app_state/API 使用。 |
| `src-tauri/src/app_icon.rs` | 固定图标枚举、包内 PNG 解码及窗口/托盘更新，由 main 和 Host RPC 使用。 |
| `web/static/app-icon/website/icon_32.png`、`web/static/app-icon/website/icon_256.png` | 官网图标 favicon/选择预览，由当前图标生成器生成。 |
| `web/static/app-icon/orange/icon_32.png`、`web/static/app-icon/orange/icon_256.png` | 橙色图标 favicon/选择预览，来自已有公开分支。 |
| `web/static/app-icon/teal/icon_32.png`、`web/static/app-icon/teal/icon_256.png` | 青色图标 favicon/选择预览，来自已有公开分支。 |
| `web/static/app-icon/violet/icon_32.png`、`web/static/app-icon/violet/icon_256.png` | 紫色图标 favicon/选择预览，来自已有公开分支。 |
| `tests/test_app_icon.py` | 图标列表、状态、拒绝非法输入、host 失败与 favicon 契约。 |
| `src/invoice_hub/release/windows_alpha_metadata.py` | 现有 update_service 所需的 Windows alpha 元数据校验；不会自动发布或切换 Feed。 |
| `tests/test_windows_alpha_metadata.py` | alpha 元数据格式、身份和发布资产约束。 |
| `scripts/dev/smoke_windows_portable.ps1` | 已有 Windows BAT 验包脚本，检查进程归属和包内产物；不代表 Tauri EXE 验收。 |

现有文件同时恢复 WebView 目录/打印偏好、picker 调度、监控状态/同步进度和 Windows 启动恢复；工程路径不变。构建器仍仅 stage/build/verify，不提供发布动作。

2026-09-07 接入已有 Windows Tauri ZIP 工具：`scripts/dev/tauri_windows_portable.py` 负责干净快照 stage/build/verify；`src-tauri/tauri.windows.conf.json` 复用默认图标与固定端口构建 raw host；`src/invoice_hub/release/verify_tauri_windows_portable.py` 校验白名单、逐文件 SHA、manifest、GUI subsystem、runtime 与 receipt；`tests/test_tauri_windows_portable.py` 覆盖合法、篡改、缓存、官网越界和产品身份。官网只按 `website.py` 列表复制，不引入候选分支 Feed/handoff 工具。内置皮肤修改仍位于原有 CSS/manifest，不新增业务 DOM。

每一行包含三类信息：

- **职责/入口**：这个文件为什么存在，优先从哪个符号理解。
- **上游与下游**：它读取谁、被谁消费，或者产生什么文件。
- **修改影响**：至少要联动检查的测试、页面、文档或发布入口。

依赖总方向：

```text
用户入口/页面
  → api
  → services
  → monitoring / extraction / projections / targets / platform
  → domain / storage
  → 源发票、投影文件、运行状态和 SQLite
```

`services/app_state.py` 是组装根（ENG-03/ENG-08）：用例实现在 `services/` 下的领域服务里，路由以 `state.<服务>` 直接调用，按下表找对应文件；新逻辑写进领域服务，不加入 AppState。

<a id="directory-rules"></a>

## 目录规则

- `src/invoice_hub/domain`：领域模型与契约
- `src/invoice_hub/extraction`：PDF/OFD/XML/OCR 轻量提取
- `src/invoice_hub/projections`：CSV/XLSX/JSON 投影
- `src/invoice_hub/targets`：路径解析与运行态自愈
- `src/invoice_hub/api`：FastAPI 应用工厂、页面与共享请求辅助；领域 API 路由放 `api/routes/<领域>.py`，不再写回 `app.py`
- `src/invoice_hub/services` 负责领域服务和本机 Agent 网关。
- `src/invoice_hub/mcp` 负责协议、工具定义与客户端，单次命令从 `cli.py` 进入。
- `src/invoice_hub/invoicing` 负责开票规则与模板。
- `src/invoice_hub/platform`：Windows 启停、进程、通知、原生选择器、打开文件
- `src/invoice_hub/storage`：文件真值读写与 SQLite 任务/事件
- `src/invoice_hub/bank`：银行对账单/回单适配器、勾稽、回单匹配、建议分录、脱敏底稿，以及参考凭证草稿与捷锐导入文件（只读源文件与 `凭证/`，命令行入口）
- `src/invoice_hub/release`：发布构建与验收辅助
- `updates/stable/` 保存成对生成的手工下载元数据。安装包只放在 GitHub Releases。
- `web`：模板与静态资源；`web/static/app/` 只放 `frontend/` 的提交构建产物，不手改
- `frontend`：Vue 3 工作区前端源码（Vite/TypeScript/Pinia/Vue Router/Vitest），新界面功能在这里实现，构建到 `web/static/app/`
- `scripts/windows`：正式 Windows 用户入口
- `src-tauri` 负责 Windows 与 macOS 当前桌面宿主、原生交互和后端生命周期。
- `macos/InvoiceHubMac` 保留 SwiftUI/WKWebView 参考壳与迁移资料。
- `scripts/dev`：开发、Docker、门禁脚本
- `integrations`：可选独立服务的源码与部署说明，不由桌面入口启动，不存凭据或运行态；反馈中转见本页同日文件表
- `tests`：自动化测试与黄金样本
- `runtime`、`运行状态`、`dist`：本地运行态和发布产物，必须 ignored
- 根目录允许保留 `启动一站式发票汇总系统.bat`、`停止一站式发票汇总系统.bat`、`停止一站式发票汇总系统并停止监控.bat` 和本机生成的 `启动一站式发票汇总系统.lnk`，作为用户第一视图入口；`.lnk` 不纳入 Git。
- 根目录 `检查启动环境.bat` 为只读诊断入口，开发与测试可传 `-ConfigPath`；启动冲突必须给出可见提示、监听 PID 和可读取的程序路径，权限不足必须显式说明。诊断不能授予所有权或自动结束其他环境进程。Windows Desktop 单实例按安装路径与运行目录隔离，不同环境仍共用固定端口并明确拒绝冲突；正式 EXE 必须保留 InvoiceHub 的产品名和文件描述，托盘提供运行诊断。

## 2. 仓库根、配置与治理

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `.editorconfig` | 编辑器基础格式约定。 | 影响所有文本文件；变更需检查 PowerShell 5.1 的 BOM 特例。 |
| `.gitattributes` | Git 文本和换行属性。 | 以 `text=auto` 固定自动识别的普通文本为 LF，保持二进制 `-text`，BAT/PS1 与 BOM CSV 保留 Windows 换行；与 clean checkout 及跨平台 Git archive/Core Build ID 一致性相关。 |
| `.gitignore` | 排除 runtime、dist、缓存、快捷方式和投影。 | 与发布构建排除规则、工作区状态分类共同保护本机数据。 |
| `.github/workflows/ci.yml` | Windows x64 与 macOS arm64 非发布 CI，另含 ruff、Rust（macOS/Windows）与 Vue 前端作业。 | 默认浅 checkout，运行源码/发行/文档/脚本、Node 交互测试、`cargo fmt/clippy/test` 和前端类型检查/组件测试/提交构建可复现门禁；Windows clippy 暂只报告（ENG-01）；发布 Git 夹具必须自行兼容浅边界；`contents: read`，不签名、不上传 Release。 |
| `.github/workflows/pages.yml` | GitHub Pages 静态部署工作流（官网 + 已校验 `updates/` 更新源）。 | 使用哈希锁安装依赖，调用 `scripts/dev/stage_pages_site.py --require-paired-feeds` 仅打包白名单官网资源并强制先校验成对 `manual.json`/`latest.json` 一致性，校验失败即阻断部署。 |
| `updates/stable/manual.json` | Windows 便携 ZIP 与 macOS 预览 DMG 的手工下载信息。 | 从公开下载、收据及源码生成，使用实际发布时间。见[更新体系](../release/UPDATE_SYSTEM.md)。 |
| `updates/stable/latest.json` | Windows 旧格式兼容信息。 | 从同一份双端信息派生。部署前核对版本、来源与 Windows 包一致。 |
| `.github/workflows/windows-portable-zip.yml` | 无签名 Windows x64 便携 ZIP 自动构建与实测验包工作流（`workflow_dispatch` 与发版分支定向触发）。 | 在 `windows-latest`（x64）上准备锁定 Python 3.14.6 与 Java 21 OFD 组件、调用 `scripts/dev/tauri_windows_portable.py build/verify` 并在隔离环境下执行包内后端、监控与原生 OFD 渲染烟测，仅上传 Actions 产物，不签名、不创建 Release、不改动 Pages。 |
| `.github/workflows/macos-reference-shell.yml` | SwiftUI 参考壳的 `swift test`。 | 仅在 `macos/**`、`version.py`、`build_manifest.py` 或本文件变化时触发；参考壳已冻结，Tauri 是发行宿主。 |
| `.github/workflows/dco.yml` | 拉取请求的 DCO sign-off 检查。 | 遍历 PR 中的非 merge commits，缺少 `Signed-off-by` 即失败；合并前将其配置为 `main` 的 required check。 |
| `.github/dependabot.yml` | Dependabot 的 GitHub Actions 与 pip 周期更新配置。 | 仓库公开后由 GitHub 读取；不修改产品包或 release identity。 |
| `AGENTS.md` | 全仓库必读规则与按需阅读入口。 | 所有任务先读；跨模块任务再按本架构地图选读专题。 |
| `CHANGELOG.md` | 当前重构和旧项目迁移历史。 | 为复杂保护逻辑提供历史原因；任何项目变更都更新[未发布](../../CHANGELOG.md#未发布)。 |
| `CLAUDE.md` | 兼容其他编码 Agent 的快速入口。 | 简短兼容入口，指向 `AGENTS.md`、功能规则索引和架构专题，不复制业务细则。 |
| `IMPLEMENTATION_STATUS.md` | 当前完成度、基线与未完成能力。 | 与 README、迁移清单和架构债务状态同步。 |
| `LICENSE` | AGPL-3.0-or-later 完整许可证文本。 | 进入源码快照和双平台成品；发布前仍需人工法律复核。 |
| `NOTICE` | 版权、AGPL、商标、贡献者版权和用户数据边界声明。 | 与 LICENSE、THIRD_PARTY_NOTICES 和公开仓库治理一致；不把用户发票或生成物自动纳入 AGPL。 |
| `CONTRIBUTING.md` | 贡献流程、最小验证和 DCO 说明。 | PR 必须带 sign-off；贡献者保留版权并按 AGPL-3.0-or-later 提交。 |
| `SECURITY.md` | 私密漏洞报告与安全范围说明。 | 公开仓库已启用 private vulnerability reporting；不得在公开 issue 贴秘密、发票或配置。 |
| `CODE_OF_CONDUCT.md` | 社区行为与处理边界。 | 适用于 issue、PR、review 和项目沟通。 |
| `PRIVACY.md` | 本地数据处理、更新请求和 GitHub 交互的隐私说明。 | 不引入遥测；公开贡献不得附真实发票、公司资料或凭据。 |
| `README.md` | 用户与开发者的首要运行说明。 | 链接正式入口、产物位置、测试和本架构文档。 |
| `THIRD_PARTY_NOTICES.md` | Python、Swift、字体与其它第三方依赖声明入口。 | 与依赖锁、SBOM、Sparkle/Python runtime 发行审查联动。 |
| `pyproject.toml` | Python 版本、依赖、pytest 和包元数据。 | 被本地测试、Docker、Windows Python 入口和 core 包使用。 |
| `package.json` | Tauri host 的 npm 产品身份、pnpm 版本和 JavaScript 直接依赖声明。 | 产品版本由 `tauri_version_sync.py` 从 `version.py` 派生；不承载业务前端。 |
| `pnpm-lock.yaml` | Tauri CLI/API 的完整 JavaScript integrity lock。 | 仅在显式 `--install-js` 或开发者手动 pnpm 安装时消费；不得用它替代 Cargo lock。 |
| `rust-toolchain.toml` | Rust/Cargo 1.85.0 与两首发 target 的固定工具链声明。 | `tauri_doctor.py` 诊断；无 Rust/Cargo 或 `src-tauri/Cargo.lock` 时 host 必须保持未就绪。 |
| `.cargo/config.toml` | Cargo 的 MSRV-aware 解析策略。 | 必须保留 `fallback`，避免直接 Tauri 版本不变时被较新的传递依赖悄然抬高到 Rust 1.85 以上。 |
| `requirements/runtime.in` | 双平台共享运行依赖输入。 | Windows/macOS 平台输入 include；不能直接替代哈希锁。 |
| `requirements/runtime-windows-x64.in` | Windows x64 运行依赖输入，含 watchdog。 | 编译为 Windows Python 3.14 哈希锁。 |
| `requirements/runtime-macos-arm64.in` | macOS arm64 运行依赖输入，不含 watchdog。 | 编译为 Mac Python 3.14 哈希锁；使用内置 polling observer。 |
| `requirements/dev.in` | 开发/测试依赖输入。 | 编译为开发哈希锁。 |
| `requirements/release-tools.in` | pip-tools 与 CycloneDX 等发行工具输入。 | 只用于构建/审计，不进入用户 runtime。 |
| `requirements/test-tools.in` | CI 测试工具输入。 | 让 CI 工具自身也经哈希固定。 |
| `requirements/lint-tools.in` | 静态检查工具（ruff）输入。 | 与 test-tools 分开，避免改动 Windows 重打包配置绑定的测试锁。 |
| `requirements/windows-x64-py314.lock` | Windows x64 Python 3.14 运行时哈希锁。 | runtime/package manifest、SBOM、wheelhouse 和验包共同核对。 |
| `requirements/macos-arm64-py314.lock` | macOS arm64 Python 3.14 运行时哈希锁。 | Mac embedded runtime、SBOM 与发布验证共同核对。 |
| `requirements/dev-py314.lock` | Python 3.14 开发依赖哈希锁。 | 开发环境与完整 pytest 使用。 |
| `requirements/release-tools-py314.lock` | 发行工具哈希锁。 | 生成/验证锁和 SBOM 的受控环境使用。 |
| `requirements/test-tools-py314.lock` | CI 测试工具哈希锁。 | CI bootstrap 使用，不进入成品。 |
| `requirements/lint-tools-py314.lock` | ruff 的 macOS arm64 / Windows x64 / Linux x86_64 wheel 哈希锁。 | 仅 CI lint 作业与本地开发安装；规则集在 `pyproject.toml` 的 `[tool.ruff]`，不进入成品或发布源码必需清单。 |
| `docker-compose.yml` | 开发/Mac 验证用测试容器。 | 调用 `scripts/dev/run_docker_tests.sh` 对应的 pytest 环境；不是 Windows 正式依赖。 |
| `config/app.local.json`（ignored 本机文件） | localhost 本机配置结构；不存在时由 `targets.load_config` 或 Windows 首启生成。 | 可能含真实路径，不纳入 Git、对应源码或成品；core 构建另写脱敏 `config/app.default.json`。 |
| `启动一站式发票汇总系统.bat` | 根目录正式启动入口。 | 转发到 `scripts/windows/启动localhost汇总页.bat`；修改后必须做正式 BAT 验收。 |
| `停止一站式发票汇总系统.bat` | 只停止 localhost 的固定入口。 | 转发到 `scripts/windows/停止localhost服务.bat`；不得停止 monitor。 |
| `停止一站式发票汇总系统并停止监控.bat` | 先停 monitor 再停 localhost。 | 转发到 stop-all BAT；语义不能被设置页偏好改变。 |
| `导入旧版设置.bat` | Windows 新目录安装后的显式设置迁移入口。 | 转发到白名单迁移 PS1；不复制业务文件和运行态。 |
| `发票文件/.gitkeep` | 脱敏默认 `watch_dir` 的空目录占位。 | core 包会重建同名目录；实际发票和成本产物不纳入 Git。 |

## 按需读取的功能规则

规则正文从 AGENTS.md 迁入以下专题；查找先读 [任务索引](AGENT_TASK_MAP.md#quick-lookup)。

| 文件 | 职责 | 关系与维护 |
|---|---|---|
| `docs/architecture/rules/AGENT_ACCESS.md` | 本机配对、只读访问、审批、活动和适配器边界。 | [网关任务与验收](AGENT_TASK_MAP.md#task-agent-access) |
| `docs/architecture/rules/INVOICE_EXTRACTION.md` | 发票提取、金额与同票分类的强制约束。 | 从 AGENT_TASK_MAP 按问题进入；维护功能规则并回查对应源码与验收。 |
| `docs/architecture/rules/COST_ANALYSIS.md` | 成本明细与开票参考的强制约束。 | 从 AGENT_TASK_MAP 按问题进入；维护功能规则并回查对应源码与验收。 |
| `docs/architecture/rules/MONITORING.md` | 后台同步、监控与关闭的强制约束。 | 从 AGENT_TASK_MAP 按问题进入；维护功能规则并回查对应源码与验收。 |
| `docs/architecture/rules/WEB_UI.md` | 页面、单据、预览、打印与皮肤的强制约束。 | 从 AGENT_TASK_MAP 按问题进入；维护功能规则并回查对应源码与验收。 |
| `docs/architecture/rules/BOOKKEEPING.md` | 业务资料夹与做账的强制约束。 | 从 AGENT_TASK_MAP 按问题进入；维护功能规则并回查对应源码与验收。 |
| `docs/architecture/rules/TAX_WORKBENCH.md` | 税务工作台与税务计算器的强制约束。 | 从 AGENT_TASK_MAP 按问题进入；维护功能规则并回查对应源码与验收。 |
| `docs/architecture/rules/WINDOWS.md` | Windows 正式入口与启动的强制约束。 | 从 AGENT_TASK_MAP 按问题进入；维护功能规则并回查对应源码与验收。 |
| `docs/architecture/rules/MACOS.md` | macOS 平台与 SwiftUI 参考壳的强制约束。 | 从 AGENT_TASK_MAP 按问题进入；维护功能规则并回查对应源码与验收。 |
| `docs/architecture/rules/TAURI_HOST.md` | Tauri 宿主、所有权与更新事务的强制约束。 | 从 AGENT_TASK_MAP 按问题进入；维护功能规则并回查对应源码与验收。 |
| `docs/architecture/rules/RELEASE.md` | 公开基线、构建与发行的强制约束。 | 从 AGENT_TASK_MAP 按问题进入；维护功能规则并回查对应源码与验收。 |

## 通用交接开发工具

| 文件 | 职责 | 联动与验收 |
|---|---|---|
| `scripts/dev/agent_handoff.py` | Agent 无关的线程引用映射、短摘要、按需详情、现场指纹、CAS、增量事件和中断恢复。 | 私有 JSON/Markdown 只写仓库外；交接协议、入口、合成回归。 |
| `scripts/dev/rehearse_upgrade.py` | 公开 v1.0.0 与当前核心的独立进程升级、重启和回退。 | 仅读取固定 Git 对象，临时合成状态，见[发版清单](../release/RELEASE_READINESS.md)。 |
| `scripts/dev/release_workspace_fixture.py` | 调用测试构造器生成双公司合成验收 ZIP。 | 仅创建仓库外新文件，含预期结果与哈希。 |
| `scripts/dev/build_agent_handoff.py` | 从明确公开源码与固定运行时或可信旧包的 runtime 生成便携包及逐文件清单。 | 拒绝归档越界、私有成员与篡改；双平台运行限制分别记录。 |
| `docs/AGENT_HANDOFF.md` | 通用协议、命令、字段、恢复步骤及跨 Agent 接手入口；也是便携包说明。 | AGENTS/CLAUDE 共用，独立于厂商会话。 |
| `tests/test_agent_handoff.py` | 普通文件接力、并发 CAS、坏状态/断尾恢复、未知操作与私有目录边界。 | 不使用真实业务资料或模型 API。 |
| `tests/test_agent_handoff_packaging.py` | 合成 runtime 的白名单、复现、路径/哈希和包篡改拒绝。 | 合成平台载荷不冒充真实内嵌运行时或平台验收。 |

<a id="doc-files"></a>

## 3. 文档

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `docs/README.md` | [文档导航](../README.md) | 首页与使用指南共用的入口。按实际任务选操作步骤、排障或工程地图。 |
| `docs/DEVELOPMENT_ARCHITECTURE.md` | [开发架构](../DEVELOPMENT_ARCHITECTURE.md) | 总图、模块职责与专题选择。 |
| `docs/architecture/PLATFORM_ARCHITECTURE.md` | 共享核心、Windows/macOS 责任矩阵、所有权和启动时序。 | 平台入口、选择器、进程控制、构建握手或发布边界变化时更新。 |
| `docs/architecture/FILE_MAP.md` | 本文件；逐文件工程地图。 | 新增、删除、移动文件时同步，并由文档契约测试检查。 |
| `docs/architecture/INTERFACES_AND_FLOWS.md` | 页面/API/SSE/进程/产物关系。 | 接口、前端消费、状态语义或运行时序变化时更新。 |
| `docs/architecture/DATA_AND_ALGORITHMS.md` | 模型、数据库、投影和算法教学。 | 字段、公式、解析证据、状态 JSON 或数据库变化时更新。 |
| `docs/architecture/AGENT_TASK_MAP.md` | 按任务定位代码、联动点和验收。 | [AGENTS](../../AGENTS.md) 与 [CLAUDE](../../CLAUDE.md) 共用[开工](AGENT_TASK_MAP.md#task-start)与[收尾](AGENT_TASK_MAP.md#task-closeout)步骤。 |
| `docs/architecture/COMMENT_RATIONALE_MAP.md` | 注释债和设计原因清单。 | 后续复杂模块真实改动时据此逐点补注释，不批量注释。 |
| `docs/BASELINE_FROM_OLD_PROJECT.md` | 旧项目能力迁移基线。 | 只用于行为对照，不规定重构版目录；与迁移清单互补。 |
| `docs/legacy/OLD_WORKSPACE_CHANGELOG_INDEX.md` | 旧工作区功能与故障的脱敏回溯索引。 | 只提供类别、不变量和当前查询入口；原始非公开 Changelog 不得复制、链接或写入公开工作树。 |
| `docs/GIT_BRANCH_WORKTREE_FORK_GUIDE.md` | 分支、worktree、PR 和回退操作指南。 | 受 AGENTS Git 规则约束；稳定基线变化时同步。 |
| `docs/MAC_WINDOWS_WORKFLOW.md` | Mac 开发与 Windows 正式验收分工。 | 与 Docker、PowerShell、正式 BAT 和发布验收相关。 |
| `docs/MIGRATION_GAP_CHECKLIST.md` | 旧能力迁移缺口和验收状态。 | 功能迁移、验收口径和开发交接能力变化时更新。 |
| `docs/PRODUCT_BACKLOG.md` | 未来工作总览：设计稿与原型索引、已确认但未排期的优化与新功能、待修复缺陷，含编号、优先级、状态、证据、方案、验收标准与影响范围。 | 发现值得做但本轮不做的改进时登记；排期、完成或放弃时更新状态并链接 CHANGELOG；证据不得含真实业务数据。 |
| `docs/COST_ANALYSIS_V2_DESIGN.md` | [成本、库存与定价设计](../COST_ANALYSIS_V2_DESIGN.md) | 已有前后端。参见[统一成本工作台](INTERFACES_AND_FLOWS.md#cost-wave2)。 |
| `docs/AGENT_ACCESS_DESIGN.md` | [本机配对、四项任务、升级与排障](../AGENT_ACCESS_DESIGN.md) | [实现范围](../../IMPLEMENTATION_STATUS.md#agent-status)区分已集成的只读网关、联调增量与暂缓的写工具。 |
| `docs/AUTOMATION_WORKFLOWS_AND_SPECIALIZATION_DESIGN.md` | [自动化工作台与后续设计](../AUTOMATION_WORKFLOWS_AND_SPECIALIZATION_DESIGN.md) | 已有下拉导航。浏览器自动化与后续场景按条目核对。 |
| `docs/INVOICE_BUSINESS_LAYER_DESIGN.md` | [开票业务规则与官方模板](../INVOICE_BUSINESS_LAYER_DESIGN.md) | 档案、计划、暂存与确认见[本地开票流程](INTERFACES_AND_FLOWS.md#invoice-draft-flow)。 |
| `docs/SETTINGS_ARCHITECTURE_DESIGN.md` | [设置分组与作用域](../SETTINGS_ARCHITECTURE_DESIGN.md#sections) | 分类跟随 `frontend/src/settingsRegistry.ts`，包括税务知识库和 Agent 与 MCP。 |
| `docs/MONITORING_AND_LOGGING.md` | monitor 状态、日志和诊断说明。 | 与 `monitoring/*`、MonitorBridge 和设置页运行状态联动。 |
| `docs/release/HISTORY_SANITIZATION_EXECUTION.md` | 公开历史净化、私有备份、候选内容审计、全 ref 验证和托管面复核的执行记录。 | 公开 Git 图、发布资产、仓库可见性或 Tauri 开发线变化前必须更新。 |
| `docs/release/TAURI2_EXECUTION_PLAN.md` | 公开 Tauri 2 分阶段计划、实验决策记录、重打边界和当前阻断项。 | 改动 Tauri host、依赖锁、生命周期、更新或平台验收时先更新实验记录。 |
| `docs/release/L11_A_INTERNAL_ALPHA_PLAN.md` | internal-alpha macOS arm64 App/DMG 的受限实验、构建身份与隔离启动烟测记录。 | 只记录内部评审证据；artifact、verifier、启动边界或保留/清理决策变化时同步，不能作为公开 Release、Feed、签名或公证依据。 |
| `docs/release/RELEASE_READINESS.md` | 新版发版计划、验收矩阵与证据模板。 | 与发行规则、分支归属及验收缺口同步，准备工作不授予发布资格。 |
| `docs/release/UPDATE_SYSTEM.md` | About、Feed、cache、Sparkle、Windows 旁路升级的完整开发说明。 | 更新协议或 UI/安装流程变化时同步。 |
| `docs/release/WINDOWS_REPACKAGE_CONFIG.json` | Windows 构建链的机器可读参数。 | 每个新 RC 都必须从 `version.py`、锁和 clean source commit 重新校验，不能复用退休发布身份。 |
| `docs/jierui/view-voucher-page.selectors.md` | 公开树的外部页面自动化边界说明。 | 不保存真实选择器、地址、坐标或账套事实；W10 操作员必须在获授权的私有环境重新采集。 |
| `docs/jierui/voucher-import-template.facts.json` | 捷锐导入模板六项 readiness 事实。 | build ID 输入；未实测能力必须保持阻断状态。 |

## 4. 开发与 Windows 脚本

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `scripts/dev/build_core.ps1` | 开发侧 core 构建包装。 | 选择 `.venv` 或 `py -3`，调用 `invoice_hub.release.build_core`。 |
| `scripts/dev/windows_release_config.ps1` | 读取并校验 Windows 机器打包配置。 | 在下载、Python 选择和 staging 清理前核对 `version.py`、派生路径、锁与安全相对路径；输出配置 SHA。 |
| `scripts/dev/initialize_windows_repackage.ps1` | Windows 真机打包会话初始化门禁。 | 强制 remote release tip、HEAD、独立交付 RC_SHA 三者相等，核对工具/磁盘/clean 状态并写会话证据。 |
| `scripts/dev/prepare_windows_test_environment.ps1` | 准备隔离的 CPython 3.14.6 x64 源码测试环境。 | 同时安装 Windows runtime 锁与 test-tools 锁，使用独立 wheelhouse，并以环境内受边界校验的 `.pth` 绑定当前 RC `src`；成品 runtime 不携带该绑定。 |
| `scripts/dev/prepare_windows_runtime.ps1` | 准备精确 Python 3.14.6 x64、wheelhouse 和 runtime manifest。 | 每次从只读 `base-python` 复制产品 runtime，保留基线 `Doc`、裁剪产品 `Doc`，固定锁定安装时间并恢复环境，再规范产品 `Scripts/RECORD`；不能回退未知 Python。 |
| `scripts/dev/build_windows_portable.ps1` | Windows portable 总编排与双构建 SHA 比较。 | 接受精确 source commit；以禁用 `core.autocrlf` 的 Git archive 取源码，再调用 runtime 准备、core 组装与验包。 |
| `scripts/dev/generate_synthetic_release_fixture.py` | 生成不含真实业务信息的 PDF/XML/OFD 发布验收目录和 SHA manifest。 | Windows 真机 monitor/投影/预览验收使用；未知文件目录拒绝写入。 |
| `scripts/dev/verify_windows_portable.ps1` | 解压并验证 Windows 候选 ZIP。 | 调用 Python 静态验证并检查包内解释器/import/Tk/pip。 |
| `scripts/dev/verify_release_source.ps1` | Windows 源码、身份、测试和文档预门禁。 | CI 与真机手册共用；要求 clean source commit，并在选择解释器前拒绝非精确 Python 3.14.6 patch。 |
| `scripts/dev/run_docker_tests.sh` | Docker pytest 快捷入口。 | 调用 `docker compose run --rm test`；只用于开发/Mac 验证。 |
| `scripts/dev/run_tests.ps1` | Windows 开发测试门禁。 | 可显式绑定隔离测试 Python，执行 pytest、`compileall src tests` 和全部前端 JS 语法检查。 |
| `scripts/dev/tauri_version_sync.py` | 从 `version.py` 同步或校验 npm、Cargo、Tauri、平台配置和脚本、验包器、工作流及第三方声明的产品版本。 | `--check` fail closed；`--write` 是唯一允许写派生版本的入口。 |
| `scripts/dev/tauri_doctor.py` | 不安装任何系统工具的 Tauri 环境、锁、固定 origin 与平台 SDK 诊断。 | `--require-ready` 在 Rust/Cargo/Cargo.lock 缺失时非零退出；不生成 lock。 |
| `scripts/dev/tauri_bootstrap.py` | 先校验版本再运行 doctor 的显式 bootstrap。 | 默认只诊断；仅 `--install-js` 可安装已锁定 JavaScript 依赖，绝不安装 Rust/证书/Xcode/Visual Studio。 |
| `scripts/dev/tauri-doctor.sh` | macOS/POSIX doctor 包装。 | 只转发到 Python doctor。 |
| `scripts/dev/tauri-bootstrap.sh` | macOS/POSIX bootstrap 包装。 | 只转发到 Python bootstrap。 |
| `scripts/dev/tauri-doctor.ps1` | Windows doctor 包装。 | 使用 `py -3` 或已解析的 `python` 转发；两者均缺失时明确 `exit 2`，不安装系统工具。 |
| `scripts/dev/tauri-bootstrap.ps1` | Windows bootstrap 包装。 | 使用 `py -3` 或已解析的 `python` 转发；两者均缺失时明确 `exit 2`，不安装系统工具。 |
| `scripts/dev/tauri_dev_app.py` | macOS arm64 Tauri development `.app` 的 allowlisted staging 与 app-only build 入口。 | 普通 `stage/build` 生成 updater-disabled schema-3 manifest；显式 `stage-recovery/build-recovery` 只写 L10-E 固定不可安装 tuple。build 接受绝对 pnpm 或绝对 Tauri CLI，只构建 ignored `.app`，不生成 DMG/更新归档、不签名/公证、不启动应用。 |
| `scripts/dev/tauri_recovery_smoke.py` | L10-E macOS arm64 authenticated startup-recovery 隔离 runner。 | 只接受 plist executable/identifier/version、host manifest、launcher hash 与 core build identity 一致的精确 recovery-smoke App；创建临时 HOME/state/runtime/watch、关闭自动更新检查并预置 scope marker。localhost allowlist 只有 health、bridge status 和 bridge stop；确认身份后停止临时 monitor，并只终止自己创建的进程组，绝不调用 update check/install。 |
| `scripts/dev/tauri_public_preview.py` | macOS public-preview DMG 组装入口。 | release profile 只允许精确 disabled updater；产物是 ad-hoc、未公证且与 internal-alpha receipt 隔离。pending receipt 仅用于一次内部 verifier pass，120 秒超时或任一 verifier 失败都会带 stdout/stderr 失败。 |
| `scripts/dev/verify_tauri_public_preview.py` | macOS public-preview DMG 与独立 receipt 验证器。 | 复核 public-release 身份、ad-hoc 签名、未公证状态与 staging 布局；默认拒绝 pending 或篡改 finalizer，只接受与实际 DMG SHA-256 精确绑定的 verifier output，不把 receipt 作为正式签名或公证证据。 |
| `scripts/dev/tauri_public_preview_smoke.py` | macOS public-preview 成品 smoke 入口。 | 从 mounted DMG 复制 App、复核 receipt/ad-hoc 签名并保留 quarantine；只经 LaunchServices 与隔离 `HOME` 启动，核验 health、monitor 和结构化退出，不允许 development state override 或任意 localhost 请求。 |
| `scripts/dev/tauri_windows_public_preview.ps1` | Windows NSIS public-preview 组装与验包入口。 | 先验证下载哈希，再按应用签名、NSIS、安装器签名顺序执行并比较包内 EXE。 |
| `scripts/dev/tauri_windows_preview_stage.py` | Windows public-preview 的 clean-source staging 入口。 | 复用 Windows portable 的源码白名单与敏感内容扫描，验证 3.14.6 runtime，写 NSIS package/build/SBOM/host manifest，并将其 SHA-256 编译绑定到 Tauri host。 |
| `scripts/dev/stage_pages_site.py` | GitHub Pages 发布前静态站点与更新源组装门禁。 | 复用 `website.py` 白名单复制官网并写 `.nojekyll`；校验 `output_dir` 边界并拒绝清理含未知文件的非空目录；对 `updates/<channel>/` 按文件存在性强制要求 JSON 对象且在出现 `manual.json` 或启用 `--require-paired-feeds` 时双文件成对通过 schema 与 parity 校验。 |
| `docs/release/WINDOWS_PUBLIC_PREVIEW_CONFIG.json` | Windows public-preview 的受控 WebView2 下载、NSIS marker、包身份及安装器/SHA-256/receipt 名称锁。 | workflow 与 PowerShell 组包器必须先验证此处 SHA-256，不能以 URL 或版本号替代字节锁。 |
| `docs/release/WINDOWS_PUBLIC_PREVIEW_RUNBOOK.md` | Windows 10/11 x64 public-preview 的人工执行、取证和烟测手册。 | 只从最终精确 Tag 的 GitHub-hosted workflow 获取三项 artifact；强制两层 Authenticode、receipt/哈希、current-user 安装和未签名卸载器披露，不自动上传 Release。 |
| `.github/workflows/windows-public-preview.yml` | 仅 GitHub-hosted Windows runner、精确 Tag 手动触发的 SignPath NSIS public-preview 工作流。 | 使用两个 SignPath artifact configuration，复核内外层 Authenticode 与包内 EXE 字节一致性后，只上传安装器、SHA-256 和 receipt 三项 Actions artifact，不创建或修改 GitHub Release。 |
| `scripts/dev/tauri_alpha_release.py` | internal-alpha macOS arm64 clean-snapshot staging、Tauri App 构建、ad-hoc DMG 组装和 schema-4 receipt 入口。 | 只接受 allowlisted core、锁定 Python 3.14.6 runtime 和固定 manifest；默认拒绝 dirty source、用户状态、Windows 文件、updater/Feed/Release 输入；可用 `--tauri-cli` 绕过失效的 pnpm 包装层。 |
| `scripts/dev/verify_tauri_alpha.py` | internal-alpha App/DMG/receipt 的独立 fail-closed 验证器。 | 校验 manifest、launcher/runtime/package/build SHA、布局、架构、ad-hoc 签名和平台污染；不把 receipt 单独当作正式签名、公证或发布证据。 |
| `scripts/tools/jierui_probe_template.py` | 捷锐模板探测辅助入口。 | 只生成或核对结构性事实，不写真实凭证状态。 |
| `scripts/tools/jierui_voucher_import.py` | 随包 runner 包装。 | 转发到 `invoice_hub.runners.jierui_voucher_import`，要求显式 batch manifest。 |
| `scripts/windows/run_monitor_status.ps1` | monitor 状态 CLI 包装。 | 解析 Python，调用 `invoice_hub.monitoring.control status`。 |
| `scripts/windows/run_start_localhost.ps1` | localhost 正式启动器。 | 读配置、准备 runtime、启动 uvicorn、探测首页、写 PID/state/log 与 PowerShell version/edition/home 诊断并拉起浏览器。 |
| `检查启动环境.bat` | 源码/测试环境只读启动诊断入口。 | 转发正式启动器的 `-Diagnose`，支持 `-ConfigPath/-NoDialog`，不依赖 Python 可用或获取启动锁。 |
| `scripts/windows/run_start_monitor.ps1` | monitor 启动包装。 | 调用 `monitoring.control start`，成功由 ready 握手决定。 |
| `scripts/windows/run_stop_localhost.ps1` | localhost 停止实现。 | 处理 PID、仓库进程和 `server_state.json`；不调用 monitor stop。 |
| `scripts/windows/run_stop_monitor.ps1` | monitor 停止包装。 | 调用 `monitoring.control stop`，支持超时参数。 |
| `scripts/windows/InvoiceHub.Windows.psm1` | 正式 Windows 公共启动/停止真值与浏览器派发。 | 严格识别包、Python、PID、模块、root/config/port；venv 转发后的 executable 与命令行首项分别匹配可信解释器集合；health 从原始响应流按 UTF-8 解码后再比较中文路径身份；负责槽位冲突隔离。 |
| `scripts/windows/import_previous_settings.ps1` | 旧包到新包的白名单迁移包装。 | 调用 `release.settings_migration`；拒绝同根目录。 |
| `scripts/windows/创建根目录快捷方式.ps1` | 生成本机 `.lnk`。 | 目标是根启动 BAT；生成物 ignored。 |
| `scripts/windows/启动localhost汇总页.bat` | PowerShell 7 优先、5.1 后备的启动 BAT。 | 先验证 Program Files PS7，再解析 PATH/App Execution Alias；保留强制 5.1，调用 `run_start_localhost.ps1`。 |
| `scripts/windows/停止localhost服务.bat` | localhost 停止 BAT。 | 使用同一 Program Files/PATH PS7 选择规则调用 `run_stop_localhost.ps1`；保持“只停 WebUI”语义。 |
| `scripts/windows/停止localhost服务并停止监控.bat` | stop-all BAT。 | 使用同一 PowerShell 选择规则先调 monitor stop，再调用 localhost stop BAT。 |
| `scripts/windows/导入旧版设置.bat` | 包内设置迁移 BAT。 | 使用同一 Program Files/PATH PS7 与强制 5.1 规则；参数原样传给迁移 PS1。 |

<a id="host-files"></a>

## 4.1 Tauri host lifecycle boundary

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `src-tauri/Cargo.toml` | Tauri host package metadata, including the explicit `tray-icon` feature, exact direct Tauri/plugin/HMAC dependencies, Unix-only `libc` for descriptor-pinned marker storage, and pinned Windows-only `windows-sys` for handle-relative/no-reparse marker storage. | Version is derived by `tauri_version_sync.py`; direct crates are pinned to published releases and must match `Cargo.lock`. The Windows dependency documents a source-level boundary only and does not imply Windows runtime acceptance. |
| `src-tauri/Cargo.lock` | Reviewed Rust 1.85-compatible Cargo dependency graph. | Generated only in the controlled toolchain with `.cargo/config.toml`; it locks dependency integrity. Runnable development behavior additionally requires the staged manifest/launcher binding, and remains distinct from release evidence. |
| `src-tauri/build.rs` | Tauri build-script entry point. | It runs only with the exact direct crate versions and reviewed `Cargo.lock` in a controlled Rust environment. |
| `src-tauri/src/startup_diagnostics.rs` | 原生启动/运行诊断与 Windows 单实例标识派生。 | OS 监听 PID、进程路径/父进程、受限公开 health 字段；原生提示与本地日志；不授权、不停止进程。 |
| `src-tauri/tauri.conf.json` | Derived product identity, fixed localhost development origin, no config-created WebView, and disabled bundling configuration. | Must retain `http://127.0.0.1:8766`; `main.rs` creates a WebView only after the owned-backend handshake. |
| `src-tauri/tauri.dev.conf.json` | Development-only bundle configuration. | Enables only the macOS arm64 app bundle used by `tauri_dev_app.py`; it cannot be reused for DMG/NSIS, release signing, or updater inputs. |
| `src-tauri/tauri.alpha.conf.json` | Internal-alpha bundle configuration for version `0.3.0-alpha.1`. | Enables only the isolated allowlisted App resources staged by `tauri_alpha_release.py`; updater remains disabled and this config is not a public Release or notarization input. |
| `src-tauri/tauri.public-preview.conf.json` | macOS arm64 public-preview bundle configuration. | 只为 `tauri_public_preview.py` 的独立 staging 组装 release-profile DMG；host manifest 必须精确禁用 updater，不能携带 Feed 或公钥。 |
| `src-tauri/tauri.windows-preview.conf.json` | Windows x64 current-user NSIS public-preview bundle configuration. | 只接收 Windows staging、offline WebView2 installer 和无 Tauri 签名的 NSIS 打包；应用与外层安装器由 SignPath 分两步签名。 |
| `src-tauri/capabilities/no-webview-ipc.json` | Explicit zero-permission capability for the future main WebView. | Native picker access cannot become Tauri command/event IPC. |
| `src-tauri/src/lib.rs` | Fixed backend host/port constants and module exports. | Do not add business-core logic; lifecycle and Host RPC retain this origin invariant. |
| `src-tauri/src/local_http.rs` | 固定 loopback 消费者共用的有界 HTTP framing、总时限读取与脱敏错误，含传输边界回归。 | backend 启动/关闭及只读诊断使用；不提供连接、代理、任意 URL 或 ownership 授权。 |
| `src-tauri/src/backend.rs` | Bundle-manifest parsing with raw-byte SHA-256 compile binding, development/internal-alpha/release profile separation, fixed arguments, backend child ownership, HMAC challenge response, identity/OpenAPI handshake, post-preference fresh ownership revalidation, structured keep-monitor shutdown, strict child-exit confirmation, explicit confirmed kill/wait fallback, 100 ms bounded child-exit revocation, cloneable `BackendLifecycleAuthority`, private ownership-secret retention, and updater-runtime activation delegation. | The ordinary development and internal-alpha assemblers inject the compile hash while keeping updater disabled; development can enable only the exact L10-E unreachable endpoint/non-signing-key tuple with no extra updater fields. A bare checkout or mismatch exits `78`. Activation passes strict `runtime_dir`, secret, and shared authority to Host RPC only after gate release and app-state registration. |
| `src-tauri/src/monitor_recovery.rs` | Source-only lifecycle lease, fail-closed monitor pause/restore transaction, strict scope-bound marker schema, Unix descriptor-pinned/no-follow marker primitives, and platform store selection. | Every marker or bridge action requires the same released owned lease; ready-only pause and later ready restore preserve recovery obligations. For stores following the marker-store protocol, Unix whole-operation `load/publish/clear` serialization is closed by directory `flock`; stale-clear re-reads under the lock, and publish/clear sync directory metadata after the final link/unlink. Same-user direct edits bypassing the protocol remain outside the guarantee. Windows implementation lives in `monitor_recovery/windows_marker_store.rs`; other non-Unix storage returns unavailable. The module remains transport/updater agnostic and is adapted by Host RPC rather than acquiring public authority itself. |
| `src-tauri/src/monitor_recovery/windows_marker_store.rs` | Windows handle-relative marker store: opens and validates a directory handle, uses NT `RootDirectory` leaf opens and no-replace rename, rejects reparse/non-regular targets, and flushes marker data before the final operation. | Marker operations remain relative to the already-open directory handle and never resolve a caller-supplied path by name; a minimal `x86_64-pc-windows-msvc` temporary crate cross-compile passed, but there is no Windows runtime evidence and the full Tauri Windows target check remains blocked by `ring` requiring `assert.h`. |
| `src-tauri/src/monitor_bridge.rs` | Fixed-loopback `PythonMonitorRecoveryBridge` adapter with bounded direct TCP requests and authenticated status/stop/start request/response transcripts. | Endpoint, method and empty body are fixed; no caller URL/path/body or proxy is accepted. Each request uses a fresh challenge and HMAC-SHA256 under the backend-private secret without sending that secret; the exact status/body response requires one constant-time-verified proof. The recovery transaction still revalidates the released lifecycle before and after every bridge action, and ordinary browser bridge calls are not promoted into this authenticated updater authority. |
| `src-tauri/src/update_coordinator.rs` | Pure trait-injected update transaction, `VerifiedUpdate` boundary, strict verify -> pause -> install -> relaunch ordering, and restore-attempt preservation. | Installer never receives raw unverified bytes; candidate mismatch fails before pause/install/relaunch. It does not download, call Tauri updater, persist state, stop a real monitor, or request a platform restart. |
| `src-tauri/src/credentials.rs` | 源凭据的 macOS Keychain / Windows Credential Manager 适配器。 | 只接受固定句柄命名空间，错误脱敏，平台不可用时拒绝。 |
| `src-tauri/src/askpass.rs` | 宿主可执行文件的单次 askpass 入口。 | 先于 Tauri 初始化，仅转发当前任务密码，经 OpenSSH 的管道退出。 |
| `src-tauri/src/host_rpc.rs` | Private random-loopback listener, exact-origin/token/enum authorization, native picker dispatch, host-owned full updater candidates, authenticated startup restore, deferred private commit, Tauri updater adapters, and platform relaunch state. | The token and retained `Update` metadata never enter Web/Tauri IPC/Python API/logs/descendants. The listener expires a generation-checked 300-second candidate; metadata and download use 5-second timeouts. Enabled runtime activates only after gate release/manage and restores the marker first. Install atomically consumes one fresh candidate, reserves/spawns a latch worker, flushes exact success, then executes built-in verified download -> pause -> install -> relaunch. Writer/spawn/latch loss is `CommitLost` with no side effects; failed restore/transaction blocks further updater work. Windows confirms backend exit in `on_before_exit`; macOS prepares and requests restart. |
| `src-tauri/src/main.rs` | Loads a compiled-bound bundle manifest, installs single-instance/dialog/host-only-opener plugins, creates a custom macOS application Quit item with Cmd-Q, launches and registers `BackendHost`, activates the updater runtime after the released gate, initializes the selected surface, and routes `ExitRequested` through update-aware confirmed shutdown. | A checkout without the manifest exits `78`. Setup keeps the child local until tray/surface success and confirms cleanup before returning errors. Updater activation failure leaves backend/WebUI diagnostics available; successful activation emits only a non-sensitive recovery-runtime diagnostic used by L10-E. Tray Quit and custom Cmd-Q share `app.exit(0)`; reserved/executing commits block ordinary Quit, macOS `relaunch_prepared` skips duplicate shutdown, and other received exits require structured shutdown plus confirmed kill/wait fallback. |
| `src-tauri/boot/index.html` | Inert local boot asset required by the minimal Tauri configuration. | It is not a replacement frontend; the real application remains the existing localhost Web UI. |
| `src-tauri/icons/icon.png` | 512px desktop 图标 04，Tauri 窗口与托盘输入。 | 固定 8-bit RGBA；由纸白母版生成，IHDR 契约防止 tray 初始化失败。 |
| `src-tauri/icons/desktop-04.png` | 官网纸白底、墨黑 `hi.`、荧光折角的 1024px RGBA 母版。 | `generate_desktop_icon.py` 确定性生成；与平台容器保持一致。 |
| `src-tauri/icons/icon.ico` | Windows 多尺寸默认图标。 | 16/20/24/32/40/48/64/128/256px；tauri.conf.json 显式接入。 |
| `src-tauri/icons/icon.icns` | macOS 多尺寸默认图标。 | 最大 1024px；与 PNG/ICO 同母版，不代表新包已构建。 |
| `src-tauri/icons/README.md` | 第四款设计、生成命令、平台接线和字体许可。 | 图标更新同步。 |
| `scripts/dev/generate_desktop_icon.py` | Pillow + 包内 Dela Gothic One 字体的确定性图标生成器。 | 生成四个图标资源；不依赖本机字体或联网。 |
| `src-tauri/README.md` | Lifecycle scope, development assembly, and release boundary. | Update together with the execution plan whenever Cargo, lifecycle, Host RPC, updater, staging, or packaging status changes. |
| `src-tauri/tests/monitor_recovery_contract.rs` | Focused transaction and Unix marker-store contracts. | Covers ready/stopped monitor paths, marker corruption/scope/pending state, gate/lease loss, bridge failures, Unix serialization/republication and symlink rejection; it does not invoke a real monitor or updater. |
| `src-tauri/tests/update_coordinator_contract.rs` | Pure update coordinator contract tests. | Covers verified-artifact promotion, candidate mismatch, ordering, pause/install/relaunch failures and restore-attempt preservation; it does not download, install or restart. |
| `src-tauri/tests/windows_marker_store_contract.rs` | Windows marker-store source/static contract. | Locks handle-relative `RootDirectory`, no-reparse/no-replace behavior and platform gating; the minimal Windows cross-compile passed, but Windows runtime is unverified and the full Tauri target check remains blocked by `ring`/`assert.h`. |

<a id="api-files"></a>

## 5. Python 包入口与 API

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `src/invoice_hub/__init__.py` | 包说明和 `__version__`。 | 被包导入和发布元数据使用；版本策略变化时同步发布文档。 |
| `src/invoice_hub/version.py` | 产品/包版本、API 契约、通道、链接、白名单和 package ID 单一真值。 | Python、Swift 脚本、manifest、About、Feed 与测试必须一致。 |
| `src/invoice_hub/website.py` | 随包官网资源白名单、路径校验与精确复制。 | `/website/`、Core Build ID、源码快照、Windows/Tauri/Swift 组装共用；许可证随资源分发，维护脚本不公开。 |
| `src/invoice_hub/api/__init__.py` | 惰性导出 `create_app`。 | 保持外部工厂入口，同时避免执行 `api.main` 前抢先实例化默认 AppState。 |
| `src/invoice_hub/api/app.py` | FastAPI 应用工厂：生命周期、静态资源与缓存中间件、页面/官网/打印页/`/workspace` 路由、health 与桌面握手，并按固定顺序组合 `api/routes/` 路由组。 | 上游是浏览器与桌面宿主；下游是 `AppState`、模板和路由组。路由组按原位置 `include_router`，改动顺序前须核对重叠路径（如 `/api/v1/invoices/{invoice_key}`、`/api/v1/skins/{skin_id}/…`）。 |
| `src/invoice_hub/api/common.py` | 请求辅助：`_state`、同源/原生选择器/更新来源校验、桌面 host challenge、三条 monitor recovery route 的认证 transcript、做账错误映射、SSE 游标。 | 被 `app.py` 与全部路由组共用。普通 bridge 调用保持原语义；只有带完整 recovery 认证头、空 body 且 challenge 未重放的 host 请求才执行 HMAC 校验并签名精确响应；四条 picker route 与 update install 继续把 private failure 映射为固定脱敏 503。 |
| `src/invoice_hub/api/routes/__init__.py` | 路由组包说明。 | 新领域 API 在此目录新增模块并由 `create_app` 显式组合。 |
| `src/invoice_hub/api/routes/settings.py` | About、更新检查/安装、设置、偏好、诊断与 watch_dir 选择/校验/改名路由。 | `AppState` 设置与更新服务；picker 与 update install 走 `common` 的脱敏 503。 |
| `src/invoice_hub/api/routes/invoices.py` | 发票列表、删除所选、勾选合计、原票预览、批量打印与详情/手改/打开路由。 | `state.invoices/selection/preview_print` 与 AppState 的删除所选编排、`invoice_trash`、`file_preview`、`invoice_printing`；预览内容使用 `PREVIEW_CONTENT_HEADERS`。 |
| `src/invoice_hub/api/routes/costs.py` | 成本分析快照、分页视图、开票参考状态与打开汇总路由。 | `CostAnalysisService` 经 `AppState`。 |
| `src/invoice_hub/api/routes/documents.py` | 入库/出库单据状态、索引、目录与预览/导出/打开路由。 | `document_index` 与单据投影。 |
| `src/invoice_hub/api/routes/companies.py` | 公司清单路由（WS-07 第 1 步）：增删改查、子目录补建预览与确认；第 2 步的按公司只读目录与目录发票列表；`CompanyRegistryError` 映射为 `{ok:false, error:{code}}`，文件系统工作经线程池。 | 调用 `state.companies`；不得改变 `watch_dir` 或 monitor。 |
| `src/invoice_hub/api/routes/company_folders.py` | 公司自定义与默认文件夹全生命周期路由（发现未登记目录、新建空目录预览/确认、导入根内或根外本地目录、编辑显示名/角色/硬盘原子改名、移除/隐藏、恢复隐藏默认目录、原生回收站预览/确认、根内晋升为主标准槽位）；统一同源校验、线程池执行与 `CompanyRegistryError` 映射。 | 经 `create_app` 在 `companies_routes` 之后显式挂载；调用 `state.companies.folders`，绝不直接改 `watch_dir` 或执行永久删除。守护测试 `tests/test_company_folders.py`。 |
| `src/invoice_hub/api/routes/dossier.py` | 业务资料夹读取与打开路由。 | 做账与成本共用的公司资料夹。 |
| `src/invoice_hub/api/routes/appearance.py` | 皮肤列表/导入/替换/启用/重置/文件与应用图标路由。 | `skins`、`app_icons`；图标更新经 Host RPC。 |
| `src/invoice_hub/api/routes/monitor.py` | monitor bridge 状态、进度、健康检查、重建、启停与打开日志/运行目录路由。 | status/start/stop 经 `_monitor_recovery_response` 承载认证 transcript。 |
| `src/invoice_hub/api/routes/bookkeeping.py` | 做账生成、科目、凭证审阅/决定、映射规则与迁移、导出与导入批次路由。 | `bookkeeping/` 安全协议；错误经 `_bookkeeping_error_response`。 |
| `src/invoice_hub/api/routes/ocr.py` | OCR 设置、服务状态、选择与文本提取路由。 | 本地 OCR 正式包不内置。 |
| `src/invoice_hub/api/routes/system.py` | 一致性报告、任务、SSE 事件流与关闭服务路由。 | SSE 在关闭已受理后结束；关闭经 `shutdown_scheduler`。 |
| `src/invoice_hub/api/main.py` | 参数化 uvicorn CLI 入口。 | 读取 root/config/host/port 并设置环境后调用 `create_app()`，只构造一个 AppState（`api/app.py` 没有模块级实例，导入不会触发启动同步）；正式 BAT 当前直接启动 uvicorn app。 |

## 6. 领域模型

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `src/invoice_hub/domain/__init__.py` | 汇总导出领域模型。 | extraction、projections、targets、monitor bridge 从此导入契约。 |
| `src/invoice_hub/domain/models.py` | `TargetProfile`、`InvoiceRecord`、成本快照、任务和事件模型。 | API 返回、投影服务和 SQLite 事件使用；字段变化需同步前端、产物和契约测试。 |

## 7. 发票提取与分类

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `src/invoice_hub/extraction/__init__.py` | 提取层公共 API。 | 向 summary、cost、documents 暴露提取、分类、金额校验和文件枚举。 |
| `src/invoice_hub/extraction/classification.py` | 两维分类证据、标准化和冲突状态。 | 被 parsers 和 cost analysis 使用；修改需覆盖分类、汇总、API、详情和一致性。 |
| `src/invoice_hub/extraction/parsers.py` | PDF/OFD/XML 票头提取、金额防污染、同票纠偏。 | 输入源发票，输出 `InvoiceRecord`；summary、cost、documents 消费；核心回归在分类和汇总成本测试。 |

## 8. TargetProfile 与运行路径

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `src/invoice_hub/targets/__init__.py` | 导出配置、布局和档案函数。 | AppState、monitor daemon/control 和测试使用。 |
| `src/invoice_hub/targets/companies.py` | 公司清单的只读查找（WS-07），供 API 进程、monitor daemon 与后台同步子进程共用：清单路径、路径键/包含判断、根目录解析、`taxpayer_type_for`、`company_taxpayer_for(config, 目录, 月份)`；坏清单读作“无公司”。 | 唯一写入者是 `services/company_registry.py`；成本开票参考经它取纳税人类型（`projections/costs.py`、`monitoring/sync.py`、`services/costs.py`、`monitor_control.py`、`background_sync.py`）。 |
| `src/invoice_hub/targets/paths.py` | `AppConfig`、`Layout`、相对路径序列化、SHA1 `target_id`、冲突隔离，以及 `path_is_under_root` 受控根判断和 `profile_identity` 过期结果判断。 | 决定所有入口的路径解释；变更需覆盖路径、启动、monitor、打包和配置测试。 |

## 9. 文件与 SQLite 存储

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `src/invoice_hub/storage/__init__.py` | 导出文件助手和 `SQLiteRepository`。 | services、monitoring、projections 使用。 |
| `src/invoice_hub/storage/files.py` | JSON/CSV 读取与临时文件原子替换。 | manual overrides、成本状态、summary 和皮肤状态依赖；编码必须兼容 Excel/WPS。 |
| `src/invoice_hub/storage/repository.py` | SQLite `settings/tasks/events/cache` schema 与任务/事件接口。 | AppState、monitor、SSE 消费；明确不保存发票主数据。 |

## 10. 普通汇总、成本与单据投影

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `src/invoice_hub/projections/__init__.py` | 导出普通汇总与成本服务。 | monitoring 和外部调用的稳定入口。 |
| `src/invoice_hub/projections/summary.py` | `build_summary`、重复标记、CSV/XLSX schema 和写表。 | 消费 extraction；写入 profile workspace；monitor/AppState 调用。 |
| `src/invoice_hub/projections/cost_analysis.py` | PDF 坐标表格、XML/OFD 明细、校验、均价、参考价和工作簿生成。 | 成本算法核心；`costs.py`、documents 和选择/详情成本拆分使用。 |
| `src/invoice_hub/projections/costs.py` | `CostProjectionService`，状态兼容、快照、参考状态保存与同步统计。另有 `read_only_inputs`：只读返回明细行、发票校验行、品目表与税务设置，供非监控目录的公司比较使用（不刷新、不写）。 | `services/costs.py`、monitoring 调用；输出 `/api/v1/cost-analysis` 契约。 |
| `src/invoice_hub/projections/cost_outbound.py` | 手动重新汇总时读取开具发票目录：按发票号去重多格式、只采用销售方为本目录进项购买方的票、按开票参考分组键汇总销项数量与金额；文件签名缓存与汇总写入 profile 工作区 `cost_outbound_files.json` / `cost_outbound_summary.json`。 | `costs.py::refresh_outbound` 调用，复用 `cost_analysis` 的解析与分组键；不写 `watch_dir` 或开具目录。 |
| `src/invoice_hub/projections/documents.py` | 入库/出库预览、无前缀大写金额、模板列宽/扩行/打印范围和原子导出。 | AppState documents 用例调用；只读入库明细按完整来源副本去重、冲突阻断。 |
| `src/invoice_hub/projections/document_templates/电子入库单模板.xlsx` | 入库单版式真值。 | `write_inbound_workbook` 读取；版式变化需跑单据渲染/单元格测试。 |
| `src/invoice_hub/projections/document_templates/电子出库单模板.xlsx` | 出库单版式真值。 | `write_outbound_workbook` 读取；版式变化需跑单据测试。 |

## 10.1 做账安全协议

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `src/invoice_hub/bookkeeping/__init__.py` | 导出做账领域与服务入口。 | `services/bookkeeping.py` 做账用例和测试从此访问稳定符号。 |
| `src/invoice_hub/bookkeeping/paths.py` | 公司资料夹 `凭证/` 真值路径。 | 真实业务状态不得写入仓库或通用 runtime。 |
| `src/invoice_hub/bookkeeping/repository.py` | 严格 schema、写锁、revision/CAS 和诊断。 | 所有状态写入必须经此边界，异常文件 fail closed。 |
| `src/invoice_hub/bookkeeping/status.py` | 状态 v1/v2、preview/apply 迁移和业务身份。 | 禁止启动时自动迁移；审批和导出绑定 revision。 |
| `src/invoice_hub/bookkeeping/vouchers.py` | 稳定 posting key、提案 revision 和凭证生成。 | 规则变化只能生成同业务事件的新 revision。 |
| `src/invoice_hub/bookkeeping/validator.py` | `VoucherExecutabilityValidator`。 | 审批和导出必须共用，服务端结构化返回 blockers。 |
| `src/invoice_hub/bookkeeping/decisions.py` | W9 会计决定和证据。 | 与 profile、科目、辅助档案和提案指纹联动。 |
| `src/invoice_hub/bookkeeping/catalogs.py` | 账套 profile、科目和辅助核算档案。 | 绑定 company/environment/identity 及目录 SHA。 |
| `src/invoice_hub/bookkeeping/mapping.py` | 映射规则、resolver、影响预览和定向重算。 | 不得静默覆盖 manual/ai_confirmed。 |
| `src/invoice_hub/bookkeeping/mapping_migration.py` | 映射 v1 到 v2 两阶段迁移。 | apply 重验 source/preview/revision/binding/backup SHA。 |
| `src/invoice_hub/bookkeeping/import_file.py` | 凭证导入 XLSX 和 manifest 绑定。 | 输出不可变批次，文件 SHA 变化使授权失效。 |
| `src/invoice_hub/bookkeeping/batches.py` | exported 到 imported/failed/unknown 状态机。 | finalize 幂等，unknown/partial 只能 reconcile-only。 |
| `src/invoice_hub/runners/__init__.py` | 随包 runner 包边界。 | 不直接写做账状态。 |
| `src/invoice_hub/runners/jierui_voucher_import.py` | batch-bound dry-run runner。 | W8 不开放真实 apply；只接受显式 `--batch-manifest`。 |

## 10.2 银行流水底稿

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `src/invoice_hub/bank/__init__.py` | 包说明与 `WORKPAPER_SCHEMA`。 | 底稿 JSON schema 变化需递增版本并同步数据算法第 4.6 节。 |
| `src/invoice_hub/bank/__main__.py` | `python -m invoice_hub.bank` 命令行入口，参数校验与默认输出目录。 | 只调用 `workpaper.run`；不写 `凭证/`，不连接账套或电子税务局。 |
| `src/invoice_hub/bank/models.py` | 标准记录：对账单、行、回单、税费明细、校验问题；Decimal 金额解析。 | 所有银行适配器的唯一输出契约；方向按企业视角。 |
| `src/invoice_hub/bank/boc.py` | 中国银行对账单（竖线表格）与电子回单（按坐标配对标签与值）适配器。 | 新增银行另写适配器并在 `workpaper.discover` 注册；未知版式必须报错不猜。 |
| `src/invoice_hub/bank/checks.py` | 逐行余额、页脚合计、月度衔接/断档、账面期初差额、重复行。 | 底稿“校验结果”来源；错误项须先于做账处理。 |
| `src/invoice_hub/bank/matching.py` | 流水行与回单匹配：流水号+金额优先，退到日期+金额+方向唯一。 | 多候选不猜，进入人工确认。 |
| `src/invoice_hub/bank/classify.py` | 往来角色推断与建议分录（手续费/利息/缴税拆分/自然人/客户/供应商/油卡）。 | 依据文本不得含户名；户名只在 `aux`，供脱敏统一替换。 |
| `src/invoice_hub/bank/redaction.py` | 私有/脱敏视图、HMAC 稳定化名、用途词白名单、泄漏扫描。 | 扫描命中即拒绝写出；密钥与对照表只在私有目录。 |
| `src/invoice_hub/bank/ledger.py` | 读取 `凭证/科目表.json`、辅助核算档案和映射规则；按名称路径定位末级科目。 | 找不到或不唯一时返回空编码，由草稿列入待补科目，不猜相近科目。 |
| `src/invoice_hub/bank/vouchers.py` | 凭证草稿生成：销项/进项发票、银行流水、待认证进项转出、月末增值税与附加、季度印花税；默认短摘要；账套读回（序时账）对账与补记；银行对账与月度核对；原件速查；`申报数据.json` 模板。 | 读 `workpaper.analyze` 结果与发票明细投影；只产出建议凭证，不写 `凭证/`。 |
| `src/invoice_hub/bank/jierui.py` | 凭证审核表（带边框、下拉审核）、读回审核表、逐张校验、按月写捷锐导入模板、`做账习惯.json` 与 `已导出凭证.json`。 | 只导出“通过”的凭证；任一凭证不合格则该月整月不导出；同一凭证签名不重复导出。 |
| `src/invoice_hub/bank/export_profiles.py` | 通用凭证导出（BK-01）：内部统一凭证模型 `Entry/Aux`、声明式配置 `Profile`；内置捷锐（已实测）、柠檬云与用友 T3/U8 文本（实验）；`profile_from_template/match_columns` 按上传模板表头同义词对列；`write` 写 xlsx 或 GBK 文本。 | 由 `jierui.export` 在写文件一步调用；页面经 `company_vouchers.export_formats/_export_profile`。守护测试 `tests/test_export_profiles.py`。 |
| `src/invoice_hub/bank/voucher_cli.py` | `python -m invoice_hub.bank.voucher_cli draft\|export` 命令行。 | 输出到公司资料夹 `做账草稿/`；只读 `凭证/`。 |
| `src/invoice_hub/bank/workpaper.py` | 发现源文件（按首页识别版式；`parse_receipts=False` 时只解析对账单，供公司账簿）、分析、建表、原子写出私有与脱敏 JSON/XLSX、`往来单位.json` 合并。 | 两份底稿由同一构建函数经不同视图产出；不覆盖人工角色。 |

<a id="monitor-files"></a>

## 11. Monitor

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `src/invoice_hub/monitoring/__init__.py` | 导出 `MonitorState` 和 `MonitorSynchronizer`。 | 供服务层和测试使用。 |
| `src/invoice_hub/monitoring/control.py` | status/start/stop/notify CLI。 | Windows monitor PS1 调用；构造 MonitorBridge。 |
| `src/invoice_hub/monitoring/daemon.py` | 独立进程、Watchdog、1 秒事件合并、周期同步和 ready 生命周期。 | 由 MonitorBridge 启动；写 lock/status/events/log。 |
| `src/invoice_hub/monitoring/polling_observer.py` | 无第三方 watchdog 的有界轮询 observer。 | macOS 正式锁使用；保持 daemon observer 接口和事件合并语义。 |
| `src/invoice_hub/monitoring/state.py` | PID 真值、lock、文件签名、processed、Excel 手改和通知。 | daemon/synchronizer/bridge 共用；状态文件位于 target profile。 |
| `src/invoice_hub/monitoring/sync.py` | 重建决策矩阵、schema-only 刷新和普通/成本同步编排。 | daemon 和 AppState 后台启动同步调用。 |

<a id="service-files"></a>

## 12. 服务层

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `src/invoice_hub/services/__init__.py` | 导出 `AppState`、过期选择（来自 `errors.py`）、预览和打印异常及 `create_state`。 | API 应用工厂依赖。 |
| `src/invoice_hub/services/app_state.py` | 组装根：构造全部领域服务并作为公开属性暴露（`state.bookkeeping`、`state.settings` 等），持有 config、活动 TargetProfile 与 RLock，保留 health、切换 watch_dir（`update_settings`）与删除所选两条跨域编排；不再有转发方法（ENG-08）。 | 上接 API 路由与测试，下接 `services/` 下的领域服务；服务读共享状态一律经 provider，跨服务协作经 lambda 每次现查对方服务方法（对服务类或实例的打桩因此全局生效），由 `tests/test_appstate_service_wiring.py` 守护（含“AppState 不再长出转发”检查）。 |
| `src/invoice_hub/services/company_ledger.py` | 公司发票账簿纯算法 `build_invoice_ledger`（WS-07 第 3 步发票部分）：同票家族去重、三项金额与守恒判定、按月/季/年分期、期间范围、日期未识别、票面差额、各期纳税人类型、主体与跨目录提示，以及后端守恒校验。 | 由 `services/company_views.py::company_ledger` 调用；复用 `invoice_selection.selection_family_key/selection_money_value`。守护测试 `tests/test_company_ledger.py`。 |
| `src/invoice_hub/services/company_bank.py` | 公司账簿的银行流水（WS-07 第 3 步银行部分）：`list_files`/`list_bank_pdfs` 有界列出、`CachedFolderReader` 按文件签名缓存的只读解析（抵扣清单也复用）、`BankFlowReader`（只解析对账单）、`build_bank_ledger` 按账户与月/季/年汇总期初/收入/支出/期末、缺月与余额校验、对账单自检。 | 由 `company_views.py::company_ledger` 与 `company_consistency.py` 调用，复用 `bank/workpaper.discover`、`bank/checks.py`；不写公司资料夹，不后台扫描。 |
| `src/invoice_hub/services/company_consistency.py` | 公司级一致性与待核对中心聚合服务（WS-17）：只读汇集本公司全部发票目录的「待核对」与缺除税价/税金发票、跨目录同票多格式差异组、银行流水一致性（断链/期初期末/页脚/跨月断档与重叠/重复行/表外证据不全/未识别与断链银行文件）、目录新鲜度及银行/抵扣属期放错核查。 | 由 `api/routes/companies.py::company_consistency_report` 调用；复用 `company_views`、`invoice_list`、`company_bank`、`company_bank_layouts` 与 `source_move.period_folder_check`；不切换监控目录、零写源目录。守护测试 `tests/test_invoice_review_and_consistency.py`。 |
| `src/invoice_hub/services/company_deduction.py` | 抵扣核对（WS-07 第 4 步）：`parse_deduction_workbook` 读电子税务局“用途确认信息”导出（只认“发票”表、所属期与必需表头，空清单无所属期）、`read_deduction_lists`（相对路径命名、未识别清单）、`DeductionListReader`（签名缓存）、`build_deduction_check`（按号码匹配、当期/前期开票、清单有目录无、目录有清单无、未勾选、重复勾选、税额核对与后端校验）。 | 由 `company_views.py::compare` 调用；复用 `company_ledger` 的家族与月份规则；只读。 |
| `src/invoice_hub/services/company_inventory.py` | 进销存（WS-07 第 4 步）：`build_inventory_check` 按品类（`goods_family` 标准名称 + 单位，与账套库存商品明细一致）汇总两个目录的明细行，规格只作下拉细分；进货额按开票参考口径（不含税 + 不可抵扣税金），逐月调用 `bank.vouchers.cost_of_sales` 做月末一次加权；`read_book_inputs` 只读公司资料夹 `做账草稿/账套读回/序时账_*.txt` 与 `凭证/科目表.json`，期初经 `stock_opening` 取得，读回不足时按 0 起算并说明。 | 由 `company_views.py::_compare_inventory` 调用；复用 `bank/vouchers.py`（`load_booked`、`stock_opening`、`goods_family`）、`bank/ledger.py` 与 `projections/cost_analysis.py`。 |
| `src/invoice_hub/services/company_settlement.py` | 往来核对（WS-07 第 4 步）：`build_settlement_check` 应付/应收两向，户名唯一归属（含截断前缀）、本公司账户识别，红冲抵销 → 一对一同额 → 唯一 2—3 张组合的确定性匹配，未逐笔对应流水、非发票流水、户名不唯一，按往来单位的期初/本期/期末与守恒校验。 | 由 `company_views.py::compare` 调用；对账单来自 `BankFlowReader`；发票规则复用 `company_ledger`。 |
| `src/invoice_hub/services/company_payroll.py` | 工资社保（WS-05 第三阶段）：`read_excel`（两行表头按名称识别列，另读人员明细表）、`read_pdf`（文字层按 token 流识别 所属期 + 险种 + 11 个数值）、图片列为不识别；`_checks` 合计与费率核对；`mask_name/mask_id` 脱敏；`save_confirmed` 带 revision 写 `申报数据.json` 的 `社保明细`。 | 由 `company_views.py::payroll/save_payroll` 调用；草稿计提在 `bank/vouchers.py`。守护测试 `tests/test_company_payroll.py`。 |
| `src/invoice_hub/services/source_move.py` | 属期文件夹核对与移动（WS-05 第二阶段）：`folder_period` 只解析文件夹名作提示，`period_folder_check` 按内容期间（抵扣清单税款所属期、单月对账单）对照；`SourceMoveService` 计划 → 确认 → 逐文件签名复核、fsync 意图、无覆盖改名、记录结果，日志在 `runtime/local_state/source-moves/`。 | 由 `company_views.py::period_folders/prepare_source_move/confirm_source_move/source_move` 调用；复用 `company_deduction.parse_deduction_workbook`、`bank/workpaper.discover`。守护测试 `tests/test_source_move.py`。 |
| `src/invoice_hub/services/company_same_number.py` | 同号检查（WS-04）：`build_same_number_check` 按 `selection_family_key` 合并每边的发票（同票多格式只算一张），列出两边都有的号码并判断疑似重复 / 双方同一张票（两家公司一方开具一方取得），金额或销售方不同时标出；无号码的单列；校验从原始记录复算张数。 | 由 `company_views.py::same_number` 调用；复用 `invoice_selection.py`、`company_ledger.py`。守护测试 `tests/test_company_same_number.py`。 |
| `src/invoice_hub/services/company_projects.py` | 公司项目汇总（WS-03）：`remark_projects` 从成本明细读备注项目名称，`ProjectAssignmentStore` 读写公司资料夹根目录 `项目归属.json`（revision、锁、损坏拒绝覆盖），`build_project_summary` 按项目归集并与发票账簿交叉校验。 | 由 `company_views.py::company_projects/save_project_assignments` 调用；复用 `company_ledger`。 |
| `src/invoice_hub/services/company_vouchers.py` | 凭证草稿审核（WS-05 第一阶段）：`list_drafts/read_draft/save_draft` 读写公司资料夹 `做账草稿/凭证草稿_*.xlsx` 的“凭证审核”表；读取用导出的 `read_review_xlsx`，校验用导出的 `validate`（只读 `凭证/科目表.json`、`辅助核算档案.json`）；保存带文件 SHA-256 revision，只改已有行的摘要、科目编码（同步科目名称）、借贷、供应商与审核列，以及所属期 / 记账日期（移月重编号、不能选未来月份），审核通过被拒时整批不写，原子替换；`_check_sheets` 只读返回草稿的核对表；`rebook_invoice` 写记入期调整并按记住的生成参数重新生成，`_source_documents` 给出发票凭证的同期 / 跨期；`draft_inputs/generate_draft` 按命令行同一入口生成草稿，覆盖前备份到 `做账草稿/历史/` 并按来源配对沿用审核（`_review_state/_identity/_carry_review`）；`export_draft` 在确认、制单人与 revision 复核后调用 `jierui.export`（与命令行同一输入与输出位置，进程内串行）。 | 由 `company_views.py::voucher_drafts/voucher_draft/save_voucher_draft` 调用；复用 `bank/jierui.py`、`bank/ledger.py`。守护测试 `tests/test_company_vouchers.py`。 |
| `src/invoice_hub/services/invoice_tags.py` | 发票标签（WS-06）：`InvoiceTagStore` 读写本机标签定义（校验、revision、整体替换）与公司资料夹 `发票标签.json` 标记（按发票号码），删除标签时按公司清除标记，读取时忽略已删除的标签。 | 由 `company_views.py` 调用（定义路径取公司清单同目录）；只用于显示与筛选。 |
| `src/invoice_hub/services/company_registry.py` | `CompanyRegistryService`：`runtime/local_state/companies.json` 的唯一写入者（RLock + revision CAS + 原子替换，损坏时保留原文件并拒写）；六类标准子目录与识别提示（前四类复用 `dossier.BUSINESS_DOSSIER_DIR_HINTS`）、可选扩展字段（`custom_folders`、`hidden_subdirs`、`subdir_labels`）严格校验、纳税人身份生效期（`taxpayer_type_for`）、子目录补建 `plan_hash` 预览/确认与仅新建空目录。 | 上接 `api/routes/companies.py` 与 `api/routes/company_folders.py`；组合 `self.folders`（`CompanyFolderService`）；读活动 TargetProfile 只用于标记 `monitored`（按最深路径命中含外部导入目录）；`services/company_views.py` 从这里取公司与子目录，不把它当第二个 watch_dir；写入改变活动公司当月纳税人类型时回调 `state.costs.refresh_workbook_tax_profile`。守护测试 `tests/test_api_companies.py`、`tests/test_company_folders.py`。 |
| `src/invoice_hub/services/company_folders.py` | `CompanyFolderService`：公司资料夹内与外部挂载文件夹的全生命周期管理及基准功能指向（`FOLDER_ROLES`：六类默认角色 + `general`）；支持发现未登记目录、新建预览/确认（复用 `company_directory_guard` 防链接/TOCTOU）、根内/根外导入（拒绝链接/系统根/公司间重叠）、编辑与硬盘原子改名（监控与锁保护、清单失败自动回滚）、非破坏性移除/隐藏、恢复默认目录、原生回收站预览/确认（有界扫描 + `plan_hash` + `move_to_trash` 绝不永久删除）及根内自定义目录晋升为主标准槽位。 | 由 `CompanyRegistryService` 组合并共用 RLock 与 CAS；经 `api/routes/company_folders.py` 暴露；按需尝试既有 profile 锁避免为未同步目录建 `runtime/targets/<id>`。守护测试 `tests/test_company_folders.py`。 |
| `src/invoice_hub/services/company_setup.py` | WS-02 确认后新建公司根 / 六类空目录并登记；与注册服务共用锁和校验，runtime 计划 / 排他执行标记 / 意图 / 观察持久化，失败保留、未知只查不重放。 | `CompanyRegistryService.setup`；`POST /api/v1/companies/setup-jobs` 与 confirm / GET；`tests/test_company_setup.py`。 |
| `src/invoice_hub/services/dossier.py` | `BusinessDossierService`：解析当前公司资料夹、一次有界扫描快捷入口/统计并限制打开路径（ENG-03 从 AppState 原样迁出；扫描上限常量也在此）。路由以 `state.dossier` 直接调用，做账经 `business_dossier_root()` 取公司目录。 | `/api/v1/business-dossier*` 和首页消费；不得改变 `watch_dir` 扫描语义；截断统计必须明确为下界。 |
| `src/invoice_hub/services/document_rendering.py` | MuPDF 文档打开和安全分页 PNG 渲染的共享适配。 | preview/print 共用；缺依赖、加密、空文档、页尺寸和渲染失败保持结构化错误。 |
| `src/invoice_hub/services/file_preview.py` | 短期源文件预览 job、闲置续租、页面/文本缓存、SVG/XML/图片安全边界。 | 保留已选源文件顺序；15 分钟闲置 TTL、页数、像素、作业数和缓存上限防止内存滥用。 |
| `src/invoice_hub/services/invoice_printing.py` | 短期同票 PDF 打印 job 和分页 PNG 缓存。 | 不持久化票面；只接收受控 PDF，过期/容量/加密失败明确返回。 |
| `src/invoice_hub/services/preview_print.py` | `InvoicePreviewPrintService`：把首页勾选转成当前 watch_dir 内的预览源/同票 PDF 打印源，创建 job、续租、读页与受限打开，并记录事件（ENG-03 从 AppState 原样迁出）。 | AppState 创建 `FilePreviewService`/`InvoicePrintService` 后传入（目录切换时由 AppState 清空；临时识别共用预览池）；勾选校验与同票分组/来源身份/文件格式规则直接取自 `invoice_selection.py`；创建预览持 AppState 同一把 RLock。 |
| `src/invoice_hub/services/invoice_list.py` | `InvoiceListService`：普通汇总 CSV 读取缓存、手改覆盖与手改写入、筛选/排序/统计、一致性分组、详情与打开源文件（ENG-03 从 AppState 原样迁出）。 | AppState 构造，路由以 `state.invoices` 直接调用，并保留 `_clear_invoice_cache`/`_manual_overrides_path`/`_format_file_mtime` 供后台同步、重建、重命名、删除、诊断调用；缓存字段归本服务（测试经 `state._invoices` 访问）；列表构建持 AppState 同一把 RLock，手改写入持目标 profile 的 monitor 同步锁。 |
| `src/invoice_hub/services/invoice_rename.py` | `InvoiceRenameService`：按 `YY-MM-DD_销售方&购买方_金额元.ext` 批量重命名源发票，两阶段临时名、失败逆序回滚、手改覆盖随文件迁移、完成后重建（ENG-03 从 AppState 原样迁出，含命名格式常量）。 | 路由以 `state.rename` 直接调用；发票列表、monitor 状态、重建、目录检查、清缓存为其它服务的方法，以同名回调注入、每次现查。 |
| `src/invoice_hub/services/invoice_selection.py` | 首页勾选的同票分组/来源身份/金额/格式纯函数，以及 `InvoiceSelectionService`：按当前发票列表复核 `invoice_key + source_path`、勾选合计（ENG-03 从 AppState 原样迁出）。 | 单据、预览/打印直接依赖它；发票详情路由、AppState 的删除所选与路由经 `state.selection` 调用 `validated_invoice_selection`/`invoice_selection_summary`。发票列表来自 `InvoiceListService`，经回调每次现取（测试会在实例上替换）；合计持 AppState 同一把 RLock。 |
| `src/invoice_hub/services/background_sync.py` | `BackgroundSyncService` 与 spawn 子进程入口 `_run_background_sync_process`：首轮启动同步、代际与 TargetProfile 身份校验、过期结果 `server.background_stale`、旧子进程有界退役与结果等待上限（ENG-03 从 AppState 原样迁出，含超时常量）。 | AppState 与删除所选、切换目录经 `state.background.run_background_diagnostics` 触发（测试在本类上打桩以跳过启动同步），`health`/`bridge_progress` 读本服务的 `status`；测试对 `multiprocessing.get_context`、子进程入口与超时常量的打桩改为本模块。 |
| `src/invoice_hub/services/bookkeeping.py` | `BookkeepingService`：账套确认、科目/辅助核算查询、凭证生成/决定/审核、映射规则预览与保存、定向重算、捷锐导出与导入批次、状态/映射迁移（ENG-03 从 AppState 原样迁出）。 | AppState 构造，路由以 `state.bookkeeping` 直接调用。活动 TargetProfile、config、公司资料夹与成本明细路径经回调实时读取，不缓存快照；写入先取 AppState 同一把 `_lock`，再取 `bookkeeping_write_lock`。 |
| `src/invoice_hub/services/company_views.py` | `CompanyViewService`（`state.company_views`，WS-07 第 2 步）：各子目录的投影身份、上次投影状态、有界只读的过期判断（`directory_freshness`），以及按目录的只读发票列表（临时 `InvoiceListService` 只调 `list_invoices`；活动目录交给 `state.invoices`）；`company_ledger` 取进项/销项两目录行交给 `company_ledger.py`；组合 `self.refresh`（`CompanyDataRefreshService`）。 | 上接 `api/routes/companies.py`；GET 读取不建目录、不修复状态文件、不触发汇总。守护测试 `tests/test_company_views.py`。 |
| `src/invoice_hub/services/company_refresh.py` | `CompanyDataRefreshService`：已登记公司三类发票目录（成本发票/开具发票/费用报销）的后台只读增量读取；复用 `MonitorState.sync_write_lock` 与 `rebuild_generation(..., export_to_source=False)`，将完整代际只发布到本机 `runtime/targets/<id>/workspace/`，不切换 `watch_dir`、不启动第二个 monitor、不向未监控源目录写 CSV/XLSX/JSON，完成后写 `company.data_refreshed` 事件。 | 由 `company_views.py` 组合，经 `POST/GET /api/v1/companies/{company_id}/refresh-data` 暴露，在 `api/app.py` lifespan 关闭时收束线程。守护测试 `tests/test_company_refresh.py`。 |
| `src/invoice_hub/services/costs.py` | `CostService`：`CostProjectionService` 工厂、成本快照、分页视图、开票参考状态保存与打开成本汇总（ENG-03 从 AppState 原样迁出）。 | 与 `projections/costs.py` 分工：这里只决定读哪个 TargetProfile、持哪把锁，算法在投影层。每次调用在 AppState 同一把 RLock 下复制活动目标与加价率，再在该目标的 monitor 同步锁内读写；保存后清发票缓存经回调调用 `InvoiceListService.clear_invoice_cache`。 |
| `src/invoice_hub/services/diagnostics.py` | `DiagnosticsService`：诊断摘要、配置健康检查、日志尾部与脱敏支持包导出（ENG-03 从 AppState 原样迁出，含支持包上限与排除清单常量）。 | AppState 构造，路由以 `state.diagnostics` 直接调用；只读汇总设置、发票列表、monitor、成本、单据等状态，协作者以 AppState 方法同名注入、每次调用现取；支持包不含源发票与投影文件。 |
| `src/invoice_hub/services/documents.py` | `DocumentService`：单据默认值、单据目录状态、首页批量入库核对、入/出库预览、导出状态、导出与打开（ENG-03 从 AppState 原样迁出）。 | AppState 构造，路由以 `state.documents` 直接调用；`_document_index` 与 `_inbound_details` 仍由 AppState 创建后传入（documents 路由直接读索引状态）。活动 TargetProfile、成本明细路径、出库目录经回调实时读取，首页批量入库核对（`_validated_inbound_selection`）在本服务内经 `InvoiceSelectionService` 复核；出库目录的保存/最近记录仍属设置用例留在 AppState。 |
| `src/invoice_hub/services/errors.py` | `StaleInvoiceSelectionError`、`UnsupportedStartupSurfaceError`，AppState 与拆出的领域服务共用。 | 放在中立模块以免 `app_state` 与领域服务循环导入；`services` 包与 `app_state` 仍重导出同一个类。 |
| `src/invoice_hub/services/monitor_control.py` | `MonitorControlService`：API 侧的 monitor 启停/状态/健康、同步进度、手动重建与打开日志/运行目录（ENG-03 从 AppState 原样迁出）。 | AppState 构造，路由以 `state.monitor` 直接调用；设置、诊断、关闭经回调每次现查 `bridge_status/bridge_stop`（测试在本类上打桩）；手动重建持目标 profile 的同步写锁，仅当该 profile 仍为活动目标时清缓存与发事件；后台状态经回调读取。 |
| `src/invoice_hub/services/monitor_bridge.py` | monitor 子进程命令、状态真值、ready 等待和启停。 | AppState 与 control 调用；与 daemon/state 构成生命周期闭环。 |
| `src/invoice_hub/services/server_shutdown.py` | `ServerShutdownService`：结构化 localhost 关闭请求（只接受一次、按偏好保留或停止 monitor）与 Uvicorn 退出后的收尾（ENG-03 从 AppState 原样迁出）。 | 路由与应用生命周期以 `state.shutdown` 直接调用；SSE 仅在请求被接受后结束；monitor 状态/停止与偏好保存是对应服务的方法，经回调每次现查（测试在 `MonitorControlService` 类上打桩）。 |
| `src/invoice_hub/services/settings.py` | `SettingsService`：设置页数据、config 文件中的 watch_dir/最近目录/出库目录持久化与移除、偏好读写校验、监控目录检查/选择（ENG-03 从 AppState 原样迁出，含偏好与最近目录常量）。 | AppState 构造，路由以 `state.settings` 直接调用；切换 watch_dir（`update_settings`）跨 monitor/缓存/目标/启动同步，留在 AppState。config 对象归 AppState，本服务改写配置后调用 `reload_config` 回调；其它领域的协作者以 AppState 方法同名注入。 |
| `src/invoice_hub/services/skins.py` | 皮肤 ZIP 安全验证、运行态存储、启用和文件服务。 | API、AppState、common.js 使用；安全回归在 API 测试。 |
| `src/invoice_hub/services/about.py` | `AboutService`：About 构建身份、公开链接、更新检查/后台定时检查与委托宿主安装（ENG-03 从 AppState 原样迁出）。 | AppState 构造，路由以 `state.about` 直接调用；`UpdateService` 由 AppState 创建后传入（测试经 `state._update_service` 替换传输层）。宿主审批 `_host_update_*` 状态归本服务，`_host_update_lock` 非阻塞串行检查/安装；Tauri 判定用 `host_rpc.desktop_host_mode_enabled()`。 |
| `src/invoice_hub/services/appearance.py` | `AppearanceService`：皮肤导入/替换/启用/重置/文件与应用图标切换（ENG-03 从 AppState 原样迁出）。 | AppState 构造，路由以 `state.appearance` 直接调用；写入持 AppState 同一把 RLock；Tauri 宿主下先由宿主换图标再持久化。 |
| `src/invoice_hub/services/ocr.py` | `OcrService`：OCR 页的候选文件选择/列表与“未内置本地 OCR”状态（ENG-03 从 AppState 原样迁出）。 | AppState 构造，路由以 `state.ocr` 直接调用；活动目标与 config 经回调读取。 |
| `src/invoice_hub/services/update_service.py` | HTTPS 白名单更新检查、ETag/cache、版本/契约/平台产物选择和错误状态。 | About/API/启动后台检查消费；绝不执行安装。 |

## 13. 平台与发布

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `src/invoice_hub/platform/__init__.py` | 导出 Windows 平台 API。 | AppState 只通过此边界调用选择器和打开路径。 |
| `src/invoice_hub/platform/host_rpc.py` | Tauri 私有 picker/updater client、直接 backend 启动时的凭据捕获与 descendant 环境清理。 | Host 只向直接启动的后端传递 private configuration；Python 125 秒请求预算必须覆盖 Rust 120 秒 dialog 和响应余量；updater 只接受固定 `update_check/update_install`，只回传版本或成功；monitor、同步和原生子进程不得继承 token/secret。 |
| `src/invoice_hub/platform/native_dialogs.py` | Tk 原生目录/文件选择子进程。 | `platform/windows.py` 从项目根启动；取消选择也返回结构化结果。 |
| `src/invoice_hub/platform/windows.py` | 打开文件/目录、运行原生选择器、OCR 扩展名。 | AppState 在 Tauri mode 通过 Host RPC 传入固定 picker enum；其它模式保留 Tk，所有子进程清除 host credentials。 |
| `src/invoice_hub/release/__init__.py` | core 发布边界说明。 | 标记 release 包职责。 |
| `src/invoice_hub/release/build_core.py` | 从精确 Git commit 组装确定性 Windows ZIP，写脱敏配置、清单、SBOM 和文件 SHA。 | Windows 构建脚本调用；不读取本机未跟踪/业务数据。 |
| `src/invoice_hub/release/build_manifest.py` | 确定性 build ID、API 契约、做账协议和能力清单。 | health、macOS Swift 握手和 `build_and_run.sh --verify` 三方核对。 |
| `src/invoice_hub/release/dependency_lock.py` | 解析并验证平台哈希锁及 package/version。 | runtime 准备、SBOM、发行身份测试使用。 |
| `src/invoice_hub/release/runtime_manifest.py` | 绑定 runtime 树、Python、平台/架构、锁和 import probe；规范 Windows 产品 runtime。 | Windows 安装后删除顶层 `Scripts` 并以 CSV 规则同步 RECORD，Windows/Mac 构建及成品验证共同使用其余清单能力。 |
| `src/invoice_hub/release/package_manifest.py` | 绑定成品版本、平台、架构、包型、锁、Feed、source/core identity。 | health、启动器、About、更新服务与验包使用。 |
| `src/invoice_hub/release/content_scan.py` | 分作用域扫描成品/源码中的秘密和本机绝对路径。 | 自有源码/core 使用严格规则；仅哈希锁定的依赖目录允许上游构建 provenance 路径，私钥和高置信 token 始终阻断。 |
| `src/invoice_hub/release/sbom.py` | 从哈希锁生成确定性 CycloneDX 1.6 SBOM。 | 双平台成品和验证器核对 lock identity。 |
| `src/invoice_hub/release/settings_migration.py` | 新旧 Windows 包之间的配置/偏好白名单迁移与备份。 | 不复制日志、PID、SQLite、cache、皮肤或业务文件。 |
| `src/invoice_hub/release/source_snapshot.py` | 从精确 clean commit 生成确定性对应源码 tar.gz，并从 tag commit 重建受控树身份。 | `git archive` 忽略 checkout 工作树；过滤本机配置/秘密/特殊文件，重算 tree SHA、文件数与 core build。 |
| `src/invoice_hub/release/provenance.py` | 新平台公开 Feed 的最终身份门禁。 | 从实际产物/收据/源码归档重算身份，并把归档与固定 release Tag commit 的受控树逐项核对。 |
| `src/invoice_hub/release/update_metadata.py` | latest.json、Sparkle appcast 的同源生成、严格验证与 parity 门禁。 | 只允许 `generate_release_metadata` 先消费已验证 provenance 再写入；绑定三平台产物、对应源码、EdDSA、source commit 与 core build。 |
| `src/invoice_hub/release/manual_update_metadata.py` | 无签名双平台手工下载 Feed（`manual.json`，`scope=dual-platform-manual`）校验与双文件锁步生成器。 | 从真实产物与构建收据核验 SHA-256、体积、package ID、同源 `source_commit`/`core_build_id` 及收据 `verification.complete=true`，禁止伪造 `macos-arm64-sparkle`，并同步产出兼容 `v1.0.0` Windows 便携版的 `windows-only` `latest.json` 及 parity 校验。 |
| `src/invoice_hub/release/verify_portable.py` | Windows portable 精确路径白名单、反向 macOS/Python 非产品内容拒绝、身份、秘密、锁与 SBOM 验证。 | 大小写不敏感地拒绝 `python/Doc` 与 `python/Scripts`；PowerShell 验包脚本调用，不替代真实 Windows GUI/BAT。 |

## 13.1 macOS SwiftUI 壳

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `macos/InvoiceHubMac/Package.swift` | SwiftPM 产品、最低 macOS、Sparkle 依赖和测试目标。 | 开发与正式 Release/arm64 构建共用；签名/Info.plist/DMG 由 release 脚本完成。 |
| `macos/InvoiceHubMac/Package.resolved` | 精确 Sparkle 2.9.2 revision 锁。 | SwiftPM 构建与正式发行复现使用。 |
| `macos/InvoiceHubMac/README.md` | macOS 开发、握手、运行态和发布方向。 | 与平台架构及脚本参数同步。 |
| `macos/InvoiceHubMac/script/build_and_run.sh` | 构建 `.app`、准备 Python、生成 manifest、收束已知旧服务和有界 verify。 | 固定端口；OpenAPI 校验 API 方法（含预览 keep-alive POST）；TERM 超时后二次验明归属才可 KILL；PID 删除使用内容 CAS。 |
| `macos/InvoiceHubMac/script/prepare_release_runtime.sh` | 下载/校验固定 PBS arm64 Python、离线安装 Mac 锁并裁剪固定上游平台辅助文件。 | manifest 前只删除已知三个 Windows shell helper 与 pip/distlib 六个 Windows launcher，再扫描拒绝任何其它 BAT/CMD/PS1/PSM1 或 EXE/DLL/PYD/MSI/MSIX；拒绝 watchdog 与开发回退。 |
| `macos/InvoiceHubMac/script/build_release.sh` | 从 clean commit 生成 Release arm64 app、Sparkle ZIP 和 DMG。 | internal 对 App/DMG 做 ad-hoc；正式模式要求 Developer ID identity/Team ID/notary；Sparkle 使用专用 account，写 schema 4 审计收据。 |
| `macos/InvoiceHubMac/script/verify_macos_release.sh` | `.app/DMG` 的身份、runtime、架构、签名模式、公证、路径/秘密、SBOM 与反向 Windows 内容拒绝。 | 互斥支持 `--expect-internal-adhoc` 与 `--expect-notarized`，同时验 staging/Sparkle/DMG App 和 DMG；所有已签名 App 的 Python 检查禁写字节码，普通验证必须幂等；Tag-bound finalizer 只用 `--artifact-only --expect-notarized`。 |
| `macos/InvoiceHubMac/script/verify_sparkle_update.swift` | 从已签名 update App 的 `SUPublicEDKey` 验证 Sparkle ZIP 的 Ed25519 签名。 | 公钥必须匹配发行负责人显式信任根；对 ZIP 原始字节验签，不能信任收据或 sidecar 自称。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubMac/InvoiceHubMacApp.swift` | App/Scene/AppDelegate 生命周期。 | App 真正退出时才允许收束 owned 后端。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Models/AppRoute.swift` | 共享 Web 页面导航定义。 | 必需页面参与 verify。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Models/BackendStatus.swift` | 后端阶段、所有权和可见状态。 | owned 与 externalCompatible 不得混淆。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Models/BuildHandshake.swift` | manifest/health/required 三方兼容报告。 | build、API、W9 协议、能力、路径和 PID 任一不符都拒绝。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Models/StartupSurface.swift` | desktop/browser 启动方式解析与默认值。 | Mac 默认 desktop；偏好在下次启动应用。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Services/BackendPaths.swift` | Application Support 配置/runtime/PID/log 布局。 | `.app/Contents` 保持只读。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Services/InvoiceHubAPIClient.swift` | health、OpenAPI 路由/方法握手、控制和结构化 shutdown 客户端。 | 兼容探测不读取业务数据接口；必需集合包含预览 keep-alive POST；原生命令必须复用后端响应语义。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Services/InvoiceHubConfig.swift` | 固定端口和脱敏初始配置。 | 不自动换端口。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Services/LocalBackendController.swift` | 启动/连接/owned 真值/显式关闭/退出收束状态机。 | 异步完成绑定 generation/phase/health/Process PID；仅确认进程退出后清 PID 和 ownership；Sparkle marker 仅在 verified owned startup 已释放 gate 后恢复。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Services/PythonCommandResolver.swift` | 校验内置或开发 Python 路径。 | `dev-python-path.txt` 失效时明确失败。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Services/InvoiceHubSparkleUpdater.swift` | Sparkle 检查、安装前 monitor 协调、升级标记和失败恢复。 | 不绕过 Sparkle 验签；不在 Swift 迁移业务数据。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Commands/InvoiceHubCommands.swift` | 工具栏/菜单原生命令。 | 调用 `/api/v1` 后刷新可见页面。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Support/MacDirectoryPicker.swift` | `NSOpenPanel` 目录选择。 | 只返回草稿，不直接写配置。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Views/ContentView.swift` | 主布局与当前路由。 | 不承载业务算法。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Views/SettingsView.swift` | 原生壳设置和状态。 | 与 Web 设置页职责分离。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Views/SidebarView.swift` | 共享页面导航入口。 | 普通导航不暴露 backend。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Views/WebContentView.swift` | WebView 与加载状态容器。 | 使用严格握手后的固定 localhost。 |
| `macos/InvoiceHubMac/Sources/InvoiceHubClient/Views/WebView.swift` | WKWebView、origin/main-frame 限制、bridge、上传面板和打印子窗口策略。 | 通用 bridge 只向预期主框架开放；打印仅 exact `about:blank` 到同端口受控 job 路由；皮肤仅单 ZIP。 |
| `macos/InvoiceHubMac/Tests/InvoiceHubClientTests/BackendPathResolverTests.swift` | 路径、握手、所有权、关闭、Web origin 和打印子窗口策略契约。 | macOS 壳改动的最低 Swift 回归。 |

<a id="test-files"></a>

## 14. 自动化测试与样本

| 文件 | 主要覆盖 | 关联生产模块 |
|---|---|---|
| `tests/fixtures/sample_invoice.xml` | 最小结构化发票样本。 | extraction、summary、cost XML 链路。 |
| `tests/test_appstate_service_wiring.py` | ENG-03 接线守护：每个从 AppState 拆出的服务在切换 watch_dir 后，锁、活动目标与 config 仍是 AppState 的同一对象。 | 新拆出服务须登记到 `SERVICES`；构造时快照或私有锁会使对应参数失败。 |
| `tests/test_api_contract.py` | API 字段、设置、关闭、诊断、SSE、皮肤、成本、选择合计、重命名，以及 monitor recovery HMAC request/response/replay/empty-body contracts。 | `api/app.py`、`AppState` 与领域服务、skins、costs、summary。 |
| `tests/test_file_preview.py` | 预览 job、来源复核、分页、文本、容量与安全边界。 | file_preview、document_rendering、AppState、API。 |
| `tests/test_file_preview_frontend_contract.py` | 首页预览 DOM、交互和静态资源契约。 | index.html、page-index.js、app.css。 |
| `tests/test_documents.py` | 单据状态、预览、人民币大写、模板扩行、导出和路径限制。 | documents、AppState documents API。 |
| `tests/test_frontend_contract.py` | 模板、JS、CSS、资源版本、表格、SSE、设置和皮肤静态契约。 | `web/**` 与 API 字段名称。 |
| `tests/conftest.py` | 会话级守护：测试前后对仓库 `runtime/`、`发票文件/`、`config/` 做快照，任一文件变化即让整轮失败。 | 测试必须用 `tmp_path` 配置；本 checkout 有在运行的服务时可设 `INVOICE_HUB_SKIP_REPO_STATE_GUARD=1` 跳过。 |
| `tests/test_workspace_frontend.py` | `/workspace` 外壳路由、no-store、OpenAPI 隔离、提交构建的 `?v=` 内容哈希与文件集合、无 sourcemap/本机路径、前端依赖精确版本。 | `frontend/` 构建、`web/static/app/`、`api/app.py` 的 workspace 路由。 |
| `tests/test_desktop_icon.py` | 图标生成一致性、native 配置继承、PNG 位深、ICO/ICNS 尺寸和透明度/对比度。 | 图标生成器、Tauri 配置与图标资源。 |
| `tests/test_website.py` | 标准库官网资源、打包白名单、缺失资源、构建一致性和更新地址检查。 | 不依赖 pytest；实际执行 alpha 资源复制，不构建 App 或安装器。 |
| `tests/test_invoice_printing.py` | 同票 PDF 选择、打印 job、分页、过期和容量边界。 | invoice_printing、document_rendering、AppState、API。 |
| `tests/test_invoice_print_frontend_contract.py` | 首页批量打印和受控打印页的前端契约。 | index.html、invoice_print.html、page-index.js。 |
| `tests/test_invoice_classification.py` | 两维分类、上下文证据、PDF/OFD、表头和候选校验。 | classification、parsers、cost analysis、summary。 |
| `tests/test_monitoring.py` | PID、坏状态恢复、同步、lock、bridge 和文件事件。 | monitoring、targets、storage。 |
| `tests/test_paths.py` | TargetProfile、成本路径和冲突隔离。 | targets、skins。 |
| `tests/test_release.py` | core ZIP 排除规则和脱敏配置。 | release/build_core。 |
| `tests/test_build_manifest.py` | build ID、清单字段、能力、脚本 PID CAS 和 macOS 静态契约。 | release/build_manifest、macOS 脚本和生命周期。 |
| `tests/test_dependency_lock.py` | 平台锁、Python 3.14、哈希与版本单一真值。 | dependency_lock、requirements。 |
| `tests/test_release_identity.py` | 版本、package ID、manifest 和源码许可身份。 | version、package/runtime manifest、pyproject。 |
| `tests/test_sbom.py` | CycloneDX 输出的确定性和 lock identity。 | release/sbom。 |
| `tests/test_source_snapshot.py` | clean commit 源码快照、排除/秘密与确定性。 | release/source_snapshot。 |
| `tests/test_release_provenance.py` | 真实包/收据/源码/Tag 的 finalizer、Sparkle ZIP 路径和重复条目边界。 | release/provenance。 |
| `tests/test_update_metadata.py` | latest/appcast schema、三产物/core/source/EdDSA parity。 | release/update_metadata。 |
| `tests/test_manual_update_metadata.py` | 无签名双平台 `manual.json` 与 `latest.json` 生成/锁步校验、全包型映射（含 Windows `nsis` 与 macOS `preview-dmg`）、`/api/v1/about/links/download` 安全边界及 `stage_pages_site.py` 门禁。 | `release/manual_update_metadata`、`services/update_service`、`services/about`、`scripts/dev/stage_pages_site.py`。 |
| `tests/test_update_service.py` | 白名单、重定向、超时/大小、ETag/cache、版本与契约状态。 | services/update_service。 |
| `tests/test_settings_migration.py` | 配置与偏好白名单、目录隔离、路径解析、坏数据保护和第二次替换失败恢复。 | release/settings_migration。 |
| `tests/test_release_workspace.py` | 验收包逐件核验、同号、跨页金额与标签、银行、抵扣和工资社保。 | 只在临时目录运行。 |
| `tests/test_polling_observer.py` | macOS polling observer 的事件/停止契约。 | monitoring/polling_observer、daemon。 |
| `tests/test_windows_release_contract.py` | Windows BAT/PS1/module/manifest/browser/stale 静态契约，以及 fresh PowerShell 初始化器、浅源归档和确定性磁盘阈值动态契约。 | scripts/windows、scripts/dev Windows 发行链；初始化器成功路径不得依赖宿主临时卷余量，低于配置阈值必须失败且不写 receipt。 |
| `tests/test_macos_release_contract.py` | Mac runtime/build/verify/Sparkle/签名脚本静态契约。 | macOS 正式发行文件。 |
| `tests/test_company_ledger.py` | 公司发票账簿：多格式去重、冲突/未识别/不守恒不计入、免税与“10% 不是零税率”、红字冲减、文件名号码家族、季/年分期与各期纳税人类型、期间范围与日期未识别、主体与跨目录提示、种子合成账簿逐月对照，以及 API（两目录、手改字段生效、参数校验）。 | services/company_ledger、services/company_views、api/routes/companies。 |
| `tests/test_company_bank.py` | 银行流水账簿：月度期初/收支/期末、季度汇总、缺月不补 0、季度内缺月不成立、范围外月份、余额错误使自检不成立、签名缓存与文件变化、回单只计数不解析、API（并列返回、只读、`include_bank=false`、缺目录、无对账单）。 | services/company_bank、company_views、bank/workpaper；合成中国银行对账单 PDF。 |
| `tests/test_invoice_review_and_consistency.py` | `WS-17` 后端回归：10 字段手改校验（422 金额守恒与枚举拦截）、分类状态闭环与增量重建保留、一键恢复原始识别、非监控本地目录零写源目录 + 轻量同步成本校验表 + 目录级只读原票预览、公司级一致性聚合（跨目录待核对、同票多格式差异及银行流水断链/断档/未识别）。 | `monitoring/state.py`、`storage/generations.py`、`projections/costs.py`、`services/{invoice_list,company_views,company_consistency}.py`、`api/routes/{invoices,companies}.py`。 |
| `tests/test_company_deduction.py` | 抵扣核对：按真实导出版式在测试内生成合成清单；解析、当期/前期匹配与各类单列、税额不一致、跨期重复勾选、合计行不符、空清单与未识别文件、期间范围、旧版发票代码号码，以及 compare API（只读、顺序无关、拒绝无关组合与非法月份、缺目录）。 | services/company_deduction、company_views；不含真实清单。 |
| `tests/test_company_inventory.py` | 进销存：跨月加权与品目表合并、小规模/普票/待核对的进货额、卖超与进项中没有、非货物与不可读行、期间范围从滚动库存起算（含无发票的月份）、规格是品类的细分、多单位分行、账套读回期初（按品类落行、期初月之前发票不重复、读回不足保持 0 起算、损坏/缺科目表降级、无单位分录不猜），以及 compare API（未汇总时 `no_details`、汇总后结果、读取不改任何文件、放入读回后取账套期初）。 | services/company_inventory.py、company_views.py |
| `tests/test_export_profiles.py` | 通用导出：捷锐输出与引入导出配置之前的导出代码（冻结在 `tests/fixtures/jierui_export_golden.json`）逐单元格一致并沿用账套模板列序、柠檬云 35 列与“记-N”、用友 V800 文本与 GBK、已导出凭证换格式仍跳过、上传模板按表头对列与缺列报告、页面导出格式选择与拒绝越界 / 缺列 / 未知格式。 | bank/export_profiles、bank/jierui、services/company_vouchers。 |
| `tests/test_company_payroll.py` | 工资社保：按电子税务局版式读 Excel、`--` 为空、图片不识别、合计与费率不成立标出、文字层 PDF（整行与逐格两种排版）、脱敏与显示原值、确认写入保留其他键 / revision 冲突 / 手工录入月份 / 删除月份、无或损坏 申报数据.json 拒绝且不覆盖、确认后生成的草稿按该月计提、API 读取不写文件。 | services/company_payroll、company_vouchers、bank/vouchers。 |
| `tests/test_source_move.py` | 属期文件夹：文件夹名只作提示、按内容期间判定放错 / 未归属 / 无单一属期、确认后新建 `YYYY-MM` 并移动、重放不重做、同名不覆盖 / 越界 / 非法新文件夹名 / 已在目标 / 链接拒绝、计划后文件变化不移动、与监控目录重叠拒绝，以及 API（核对、计划不写公司资料夹、确认、读日志、不返回绝对路径）。 | services/source_move、company_views。 |
| `tests/test_company_same_number.py` | 同号检查：同票多格式只算一张、无号码单列、金额与销售方不同、疑似重复与跨公司双方同一张票、两家都取得仍为疑似重复，以及 API（同一公司、跨公司、有勾稽关系的组合与非发票目录拒绝、读取不改文件）。 | services/company_same_number、company_views。 |
| `tests/test_company_settlement.py` | 往来核对：一对一与唯一组合、多组不对应、同额先开先结、户名不唯一、期间期初、应收方向、红冲抵销与无原票红字、未识别发票、对账单自检失败，以及 compare API（合成中国银行对账单 PDF，只读）。 | services/company_settlement、company_views。 |
| `tests/test_company_projects.py` | 项目汇总：备注识别与人工优先、备注冲突列未归属、期间与粒度、未识别金额排除，以及 API（读取不写文件、保存写入公司资料夹、重新汇总后保留、版本冲突、清除、非法请求、损坏文件拒绝覆盖、跨源写拒绝）。 | services/company_projects、company_views。 |
| `tests/test_invoice_tags.py` | 发票标签：定义校验与版本、改名保留 id、打标记与定义顺序、目录列表附带标签且其余字段不变、按标签筛选、重新汇总后保留、删除标签清除各公司标记、损坏文件不覆盖且列表照常、跨源写拒绝。 | services/invoice_tags、company_views。 |
| `tests/test_company_views.py` | 按公司只读目录与纳税人类型优先级：投影/过期判断（新增、改动、删除、坏记录）、读取不建目录不改文件、只读列表与分页、活动目录交接、`company_taxpayer_for` 按月份、清单类型计价与保存拒绝、清单变化重写工作簿、所有 `CostProjectionService`/`MonitorSynchronizer` 构造都传入查找。 | services/company_views、targets/companies、projections/costs、services/company_registry。 |
| `tests/test_company_refresh.py` | 非监控公司发票目录后台只读读取：写入本机完整代际且 `source_exported=False`、不触碰源资料夹、不切换 `watch_dir`、`recover_exports` 保护、读取后列表/账簿立即可查、切换为活动监控后正常导出源目录、跳过活动目录与非法目录键 422。 | services/company_refresh、storage/generations、projections/incremental、api/routes/companies。 |
| `tests/test_company_vouchers.py` | 凭证草稿审核：按导出规则校验（借贷不平、科目可用、供应商档案）、写回同一单元格且导出读取器可见、其他工作表保留、不平凭证不能审核通过且整批不写、改过的已通过凭证需重新审核、过期 revision 拒绝、跨凭证行与越界文件名拒绝、改编码同步科目名称、非法请求体，以及 API 列表 / 读取 / 结构化拒绝原因。 | services/company_vouchers、company_views、bank/jierui。 |
| `tests/test_company_voucher_generate.py` | 页面生成草稿与改记入期：与 `voucher_cli draft` 逐单元格一致、重新生成先备份并沿用未变凭证的审核与改过的摘要、内容变了列入重新审核、只接受列出的读回文件与合法月份、缺发票明细的生成失败提示；改记入期后凭证移到新月份并标跨期、命令行读同一调整、撤销与调到范围外、revision 冲突与损坏文件拒绝。 | services/company_vouchers、bank/vouchers、bank/voucher_cli。 |
| `tests/test_api_companies.py` | 公司清单 API：空清单不建文件、子目录识别与歧义回退、revision CAS、根目录重复/嵌套、相对/绝对路径保存、子目录越界、纳税人生效期、补建预览/确认/过期、链接逃逸、损坏文件拒写、删除不碰文件、`monitored` 标记且不切换目录、跨来源拒绝。 | services/company_registry、api/routes/companies。 |
| `tests/test_company_folders.py` | 公司自定义与默认文件夹全生命周期及基准功能指向：新建预览/确认/计划过期、根内/根外导入与重叠/链接/损坏拒绝、外部目录 `company_for_dir` 归属、显示名与硬盘改名（含监控拦截）、非破坏移除/隐藏与默认恢复、原生回收站预览/确认（绝不永久删除）、根内自定义目录晋升并保留旧槽位，以及按 `role` 分发的后台刷新、目录发票、同号检查、属期核对、银行版式与只读工资社保预览。 | `services/company_folders.py`、`company_registry.py`、`company_views.py`、`company_refresh.py`、`company_bank_layouts.py`、`api/routes/company_folders.py`。 |
| `tests/test_company_crud_and_search.py` | Phase 1 公司级增删改查闭环与单目录深度查询回归：公司级原生回收站预览/确认与外部目录隔离、根目录重定位与安全硬盘改名（含手改覆盖迁移与失败回滚）、自建可选标准子目录与自定义子目录、检测顺带发现并导入 `extra_folders`、打开本地目录，以及 `workspace`/`party`/`buyer` 多词检索、空日期不穿透、金额/税率/项目/未打标筛选与多字段排序。 | `services/company_folders.py`、`company_registry.py`、`company_setup.py`、`company_detection.py`、`invoice_list.py`、`company_views.py`、`api/routes/companies.py`、`invoices.py`。 |
| `tests/test_company_setup.py` | 公司 picker 只填草稿、固定私有能力、来源与空 body、取消 / 脱敏失败 / 超时；新建计划不写用户根，确认仅执行一次，非法路径、重复 / 嵌套、父身份变化、部分失败、崩溃与登记观察未知、相对路径登记。 | `company_registry.py`、`company_setup.py`、`api/routes/companies.py`。 |
| `tests/test_api_bookkeeping.py` | 做账 API、错误模型和废弃接口 410。 | AppState、api、bookkeeping。 |
| `tests/test_bookkeeping_decisions.py` | W9 会计决定与提案 revision。 | decisions、vouchers。 |
| `tests/test_bookkeeping_export.py` | 批次 manifest、XLSX、签名和 finalize。 | import_file、batches、validator。 |
| `tests/test_bookkeeping_mapping.py` | 映射影响预览、CAS、胜者和定向重算。 | mapping、repository。 |
| `tests/test_bookkeeping_mapping_migration.py` | 映射 v1/v2 preview/apply。 | mapping_migration。 |
| `tests/test_bookkeeping_profile.py` | 账套、科目和辅助档案绑定。 | catalogs、validator。 |
| `tests/test_bookkeeping_projection.py` | 凭证生成、posting key 和 revision。 | vouchers、status。 |
| `tests/test_bank_vouchers.py` | 合成公司资料夹上的科目定位、进项抵扣推断、增值税测算与申报差异、审核导出、习惯学习、重复导出保护、账套读回匹配与补记编号、银行对账与原件链接、CLI。 | bank/ledger、vouchers、jierui、voucher_cli。 |
| `tests/test_bank_workpaper.py` | 合成中国银行对账单/回单 PDF 的解析、勾稽、匹配、建议分录、脱敏 fail-closed 与 CLI。 | bank 全部模块；不得引用真实业务资料。 |
| `tests/test_bookkeeping_status.py` | 严格状态仓储与迁移。 | repository、status。 |
| `tests/test_bookkeeping_validator_w9.py` | W9 可执行性 blockers。 | validator、decisions、catalogs。 |
| `tests/test_runner_dryrun.py` | batch-bound dry-run 与禁止猜测最新文件。 | runners、scripts/tools。 |
| `tests/test_summary_and_costs.py` | 金额防污染、同票纠偏、结构化成本、均价、参考状态和 schema 刷新。 | extraction、summary、cost_analysis、costs。 |
| `scripts/dev/check_doc_sync.py` | 只读核对本任务的日志和文件地图是否漏改，提示需复核的文档。 | 复用 `agent_handoff.py` 首次快照，仅用于本仓库，不打入通用交接包。 |
| `tests/test_development_documentation.py` | 检查文档可达性、本地链接与锚点、Agent 开工与收尾、文件地图、路由、基线和敏感路径。 | [文档导航](../README.md)、工程地图、Agent 两个入口与收尾检查。 |
| `tests/test_tauri_foundation.py` | 版本派生、单点 drift 修复、doctor fail-closed、固定 origin、MSRV resolver、Cargo/pnpm lock 与非安装 bootstrap。 | Tauri foundation scripts, configuration, and plan; Rust compile is separately recorded, and no platform smoke test is claimed. |
| `tests/test_tauri_dev_app.py` | Development `.app` allowlist staging、ordinary/recovery manifest 可重复性、固定不可安装 updater tuple、无权限的空 plugin-config 占位、launcher 哈希绑定与 app-only 构建参数契约。 | `scripts/dev/tauri_dev_app.py`、`src-tauri/tauri.dev.conf.json`；只证明开发组装输入，不证明 DMG/NSIS、签名、公证或平台发布。 |
| `tests/test_tauri_recovery_smoke.py` | L10-E App plist/manifest identity、临时路径、marker scope、health/monitor identity 和闭合 HTTP allowlist 契约。 | `scripts/dev/tauri_recovery_smoke.py`；不模拟 check/install，真实 startup-recovery runtime 由 L10-E 有边界的平台样本单独记录。 |
| `tests/test_tauri_public_preview_smoke.py` | mounted-DMG public-preview App identity、精确 disabled updater、隔离 Application Support、LaunchServices 启动、临时 host/backend 归属和闭合 shutdown HTTP surface。 | `scripts/dev/tauri_public_preview_smoke.py`；锁定 smoke 输入与清理边界，不替代最终 Tag DMG 的 Finder/Gatekeeper 成品验收。 |
| `tests/test_tauri_host_rpc.py` | Python Host RPC URL/token/enum、updater response narrowing、失败不回退和子进程凭据清理。 | `platform/host_rpc.py`、`platform/windows.py`。 |
| `tests/test_tauri_lifecycle_contract.py` | Tauri 生命周期静态配置、无 WebView IPC、HMAC/liveness、manifest hash 与 updater candidate/order source contract。 | `src-tauri` lifecycle boundary。 |
| `src-tauri/tests/lifecycle_contract.rs` | Fixed port、identity、OpenAPI methods、Host RPC authorization/revocation、manifest hash、candidate expiry and update order Rust integration contracts. | `backend.rs`、`host_rpc.rs`、`BackendLifecycleAuthority` delegation tests。 |

## 15. 前端公共资源

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `web/static/css/app.css` | 全站布局、表格、状态、响应式和无皮肤默认样式。 | 所有普通模板引用；修改需更新模板 `?v=` 和前端契约。 |
| `web/static/css/settings-actions.css` | 首页/设置页操作、确认对话框和通知样式。 | `index.html`、`settings.html` 引用；版本参数需同步。 |
| `web/static/js/common.js` | API 包装、转义、表格 TSV、皮肤、SSE 和导航过渡。 | 所有页面 JS 依赖；SSE 页面通过 `connectEvents` 复用重连语义。 |
| `web/static/js/system-controls.js` | 普通页面共享的关闭偏好、外部服务保护、电源确认、重试和焦点控制。 | 先于 page-settings 加载；同一 shutdown API 成功确认后通知 common.js 结束 SSE。 |
| `web/templates/system_controls.html` | 请求转圈与唯一关闭弹窗片段。 | `api/app.py::_template` 只替换固定 `{{system_controls}}`；不增加任意模板入口。 |
| `web/templates/appearance_toggle.html` | 品牌名旁的太阳/月亮切换片段。 | 九个普通模板通过固定占位替换；backend/打印页不加载。 |
| `web/static/js/appearance.js` | 明暗切换、CSS 预加载、失败提示、重复点击保护与页面状态同步。 | 复用 skins enable/reset；保留业务草稿，不在皮肤包中执行 JS。 |
| `web/static/icons/sun.svg` | Lucide Sun 本地 CSS mask。 | 默认浅灰太阳，ISC/Feather MIT 许可。 |
| `web/static/icons/moon.svg` | Lucide Moon 本地 CSS mask。 | Dark 的白色月亮，ISC 许可。 |
| `web/static/icons/power.svg` | Lucide 1.8.0 电源图标，作为固定 CSS mask。 | 所有普通页顶栏共用；悬停与键盘焦点为浅红色。 |
| `web/static/icons/LICENSE-lucide` | 电源及明暗图标 ISC 与 Feather MIT 许可。 | 随 `web/` 打包，来源同步第三方声明。 |
| `tests/frontend_interactions.test.cjs` | Node 内置 test/VM 执行真实公共 JS、关闭控制器和单据队列。 | 验证批量停止/结果未确认/迟到预览、并发请求、失败清理、按钮恢复、浏览器返回、关闭/SSE；无需新增 npm 依赖。 |
| `web/static/js/page-index.js` | 首页目录草稿、发票列表、筛选、预览续租/自动恢复、批量打印/入库交接、勾选合计和 monitor 操作。 | 消费 settings/invoices/preview/keep-alive/print/selection/bridge API；弹窗关闭必须停止续租。 |
| `web/static/js/page-costs.js` | 成本标签、表格、行级加价和状态保存。 | 消费 preferences/cost-analysis/bridge API；对应成本工作簿 sheet。 |
| `web/static/js/page-detail.js` | 发票详情、成本拆分、手改和打开文件。 | 消费 invoice detail/manual/open API。 |
| `web/static/js/page-documents.js` | 入出库标签、目录草稿、模板列宽预览、逐票批量队列、导出策略和打开操作。 | 消费 documents/preferences API；身份交接、停止/未知结果与目标切换保护，并监听汇总事件。 |
| `web/static/js/page-ocr.js` | OCR 候选目录和禁用服务状态。 | 消费 preferences/ocr API；当前不执行正式 OCR。 |
| `web/static/js/page-consistency.js` | 同票多格式一致性表。 | 消费 consistency-report API。 |
| `web/static/js/page-settings.js` | 设置中心、运行控制、重命名、偏好与诊断。 | 消费设置/bridge/documents/skins/ocr/diagnostics；关闭入口委托先加载的 system-controls.js。 |
| `web/static/js/page-skins.js` | 皮肤 ZIP 导入、替换、启用和重置。 | 消费 skins API；不执行包内 JS。 |
| `web/static/js/page-bookkeeping.js` | 凭证人审、映射规则、账套设置和批次状态。 | 消费 `/api/v1/bookkeeping/*`，持续展示服务端 blockers。 |

<a id="workspace-files"></a>

## 15.1 Vue 工作区前端

新界面（多公司工作区等）在 `frontend/` 实现，构建产物提交到 `web/static/app/`，因此发布打包、白名单和 Core Build ID 继续只消费 `web/`。旧页面（`web/templates` + `web/static/js`）在迁移完成前保持原样。

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `frontend/package.json` | 前端依赖（精确版本）、pnpm 版本与 `build/typecheck/test` 脚本。 | 升级依赖须同步 `pnpm-lock.yaml`、THIRD_PARTY_NOTICES 并重建提交产物。 |
| `frontend/pnpm-lock.yaml` | 前端依赖 integrity lock。 | CI `--frozen-lockfile` 安装；不含 registry tarball 地址。 |
| `frontend/vite.config.ts` | Vite 构建：`base=/static/app/`、固定文件名、单 bundle、无 sourcemap、`?v=` 内容哈希插件、开发代理与 Vitest 配置。 | 输出到 `web/static/app/`；改文件名会改变发布包文件集合和 FILE_MAP。 |
| `frontend/tsconfig.json` | TypeScript 严格模式配置。 | `vue-tsc --noEmit` 类型检查。 |
| `frontend/env.d.ts` | Vite 客户端类型声明。 | 类型检查入口。 |
| `frontend/index.html` | 开发与构建的 HTML 入口。 | 构建后成为 `web/static/app/index.html`。 |
| `frontend/src/main.ts` | 创建 Vue 应用并挂载 Pinia 与路由。 | 全局插件入口。 |
| `frontend/src/appearance.ts` | 共享恢复参数判断、首屏皮肤身份补齐与受控 CSS 预加载；CSS 加载有超时和取消，只接受同源皮肤 API 资源。 | `AppearanceToggle.vue`、模块列与侧栏恢复导航；不另存外观设置。 |
| `frontend/src/typography.ts` | 工作区系统正文字体预设（默认系统体 / 苹方雅黑 / 柔和圆体 / 清晰宋体）、正文字号挡位（13/14/15/16px）与可选自定义本机字体名清洗及 `localStorage`（`invoicehub.typography.v1`）持久化；首屏挂载前同步写入 `:root` 变量 `--ws-font-family` / `--ws-font-size`，不影响原始票面与导出数据。 | `main.ts`、`SettingsPreferencesPanel.vue`、`prototype.css` 与各装饰皮肤。 |
| `frontend/tests/typography-and-overview.spec.ts` | 系统正文字体预设/字号/自定义字体与新版单主按钮公司总览（含近 6 月票面节奏条跳转）前端单元测试。 | 覆盖 `typography.ts`、`SettingsPreferencesPanel.vue`、`CompanyOverview.vue`。 |
| `frontend/src/homeTasksMarkdown.ts` | 首页待办安全零 `v-html` 行内 Markdown 解析（加粗/斜体/代码/删除线/HTTPS 链接）、ISO-8601 周一首日周次与日/周/月/年周期换算及 Markdown 清单导出纯函数模块。 | `stores/homeTasks.ts`、`HomeMarkdownText.vue`、`HomeTaskBoard.vue`、`TaxFilingCalendarCard.vue`。 |
| `frontend/src/homeLayout.ts` | 首页多布局（`tasks-left` / `calendar-left` / `stacked` / `embedded`）与可拖拽分割条比例夹紧几何计算（`MIN_TASK_WIDTH=400`、`MIN_CAL_WIDTH=344`、`SPLITTER_WIDTH=12`）及 `localStorage`（`invoicehub.home.layout.v1`）纯 UI 偏好持久化。 | `HomeView.vue`、`frontend/tests/home-tasks.spec.ts`。 |
| `frontend/src/stores/homeTasks.ts` | 首页日/周/月/年 Markdown 待办 Pinia 状态仓：消费 `/api/v1/workspace/tasks*`，维护共享锚点日期、日历月打卡汇总、单日联动记录、批量 Markdown 导入、删除撤销恢复与征期一键转待办。 | `HomeView.vue`、`HomeTaskBoard.vue`、`TaxFilingCalendarCard.vue`。 |
| `frontend/src/components/HomeMarkdownText.vue` | 首页待办行内 Markdown 安全 AST 渲染组件（零 `v-html`）。 | `HomeTaskBoard.vue`、`TaxFilingCalendarCard.vue`。 |
| `frontend/src/components/HomeTaskBoard.vue` | 首页 Notion 风格日/周/月/年 Markdown 任务清单面板：四维度分段切换、原地勾选划掉、内联编辑与备注、多行 `- [ ]` 粘贴批量导入、复制 Markdown 与清理已完成（7 秒撤销）。 | `HomeView.vue`、`stores/homeTasks.ts`。 |
| `frontend/tests/home-tasks.spec.ts` | 首页安全 Markdown 解析、ISO 周期运算、日/周/月/年待办全生命周期、多行粘贴导入、撤销删除及与办税日历双向联动的前端单元测试。 | 覆盖 `homeTasksMarkdown.ts`、`stores/homeTasks.ts`、`HomeTaskBoard.vue`、`HomeView.vue`。 |
| `frontend/src/components/AppearanceToggle.vue` | 模块列明暗切换：先加载后保存并核对身份，成功才替换样式；失败保留当前外观，卸载丢弃迟到结果，恢复模式不请求 / 不保存。 | 消费既有 skins / enable / reset API，保留业务组件、草稿与勾选。 |
| `frontend/tests/appearance.spec.ts` | CSS 与保存失败、重复点击、取消 / 迟到、恢复只读的外观交接测试。 | App 草稿 / 恢复导航测试及工作区 HTTP / 真实浏览器验收相邻覆盖。 |
| `frontend/src/App.vue` | 工作区外框（WS-01）：首页、临时识别和六个经典模块的最左模块列，所有已访问视图用 `v-show` 常驻；仅首页显示侧栏与标签，更新进设置 › 关于。单一外壳 SSE 更新系统 / 公司快照，双击 `hi.` 只刷新当前首页标签或当前模块，模块切换保留滚动；外观 / 导航交接与恢复参数同步。 | `stores/workspace.ts::refreshActive`、`stores/modules.ts`、`ClassicModuleView.vue`。 |
| `frontend/src/router.ts` | 客户端路由与 `/workspace/` history 基址：`/` 首页、`/temporary` 临时识别与六个固定模块路由；旧的 `/companies`、`/directory` 与未知路径重定向到首页并保留查询。 | 深链接由 FastAPI 回落到同一外壳。 |
| `frontend/src/modules.ts` | 六模块元数据、固定同源页面允许列表、工作区导航转换及视图可见性注入键。 | `App.vue`、`ClassicModuleView.vue`、首页 / 预览可见性。 |
| `frontend/src/stores/modules.ts` | 已访问模块、显式输入目的地和局部刷新计数，只存在内存；普通切换不重建，批量入库等新输入显式刷新对应模块。 | 不持久化 URL 或业务数据。 |
| `frontend/src/components/ClassicModuleView.vue` | 独立 iframe 兼容适配器（成本工作区不再挂载），保持浏览上下文 / 草稿 / 筛选 / 滚动，当前刷新生成新上下文与 token；校验 origin + source + token，隐藏拒绝导航，加载超时 / 错误可显式重试。 | `api/workspace.py` 与 `workspace-embed.js`；原控制器继续处理全部业务确认与 CAS。 |
| `frontend/src/temporary.ts` | 临时队列、设置草稿、历史 / 结果、后台进度与展示历史双重复核、复制前来源校验，代际丢弃迟到结果。 | 复用既有 temporary-recognition API；不写正式投影。 |
| `frontend/src/views/TemporaryRecognitionView.vue` | 独立临时识别工作区：选择 / 原生拖入 / 浏览器选择回退、指针 / 键盘排序、队列、进度、历史改名 / 删除、设置、TSV 与预览入口。 | 仅当前可见页处理 Esc / 原生拖入；返回保留队列。 |
| `frontend/src/components/TemporaryPreview.vue` | 不透明选择 / 历史身份的 XML 纯文本、PDF/OFD PNG 翻页与缩放；可见时定期来源复核，隐藏 / 卸载释放 blob、取消读取并拒绝迟到结果。 | 复用 `/temporary-recognition/files/{id}/preview*`。 |
| `frontend/tests/modules.spec.ts` | 同源 / source / token 拒绝、隐藏导航、独立刷新 / 缓存、加载失败及显式交接 URL 的组件验证。 | iframe window 为模拟，真实页面加载另做浏览器验收。 |
| `frontend/tests/temporary.spec.ts` | 运行任务与当前历史同时复核、来源失效、复制前校验、迟到选择 / 读取、创建失联不重放、自动打开与 XML 纯文本。 | 既有后端 / Node 临时识别与浏览器相邻回归。 |
| `frontend/src/api/client.ts` | 同源 `/api/v1` 请求封装：超时、JSON、`detail/message` 错误映射为 `ApiError`，结构化错误带 `code` 与逐项原因 `details`；`acceptPartial` 让带逐项结果的 `ok:false`（子目录补建部分失败）返回给调用方。 | 所有视图请求经此；与后端错误模型一致。 |
| `frontend/src/api/types.ts` | 已消费 API 字段的类型子集。 | 后端字段变化时同步。 |
| `frontend/src/stores/system.ts` | health/settings 只读快照；刷新失败保留上次结果并给出错误。 | Pinia 全局状态。 |
| `frontend/src/stores/companies.ts` | 公司清单状态（WS-07）：读取、新建、修改、移除都带清单 revision，`COMPANY_REVISION_CONFLICT` 时重新读取再提示重试；子目录补建预览与按 `plan_hash` 确认；新建 setup 计划 / 确认 / 查询；`companySourceKey` 只按根与相对映射生成稳定来源键。 | 消费 `/api/v1/companies*`。 |
| `frontend/src/format.ts` | 纳税人类型、子目录状态与是否最新的中文标签；金额在十进制字符串上分组千分位，不经过浮点。 | 公司模块各组件共用。 |
| `frontend/src/views/HomeView.vue` | 首页模块（WS-01）：工作区侧栏 + 顶部标签（含右侧「清空标签」按钮与 7 秒撤销恢复）；每个打开的标签以 `v-show` 常驻，关闭或清空标签即展示去 AI 味双栏起始工作台（左侧 Notion 风格日/周/月/年 Markdown 待办清单 + 右侧重设计 12366 月度办税日历与日历联动记录，移除旧版公司启动卡片，空公司首次启动仅在底部保留精简提示）；公司被删除时其标签自动关闭；窄屏侧栏改为抽屉。 | 路由 `/workspace/`；`stores/workspace.ts`、`stores/homeTasks.ts`、`HomeTaskBoard.vue`、`TaxFilingCalendarCard.vue`。 |
| `frontend/src/stores/workspace.ts` | 首页的标签、置顶、展开的公司、侧栏宽度、按目录类型记忆的发票列表隐藏列（`hiddenInvoiceColumns`，至少保留 1 列）与“选择以进行比较”的目录；标签 id 由类型 + 对象组成（同一对象只开一个）；`clearTabs` / `restoreTabs` / `suppressNextAutoOpen` 支持单击左上角 `hi.` 或标签栏「清空标签」安全回到首页起始工作台并撤销恢复；`refresh` 计数让双击 `hi.` 只重建当前标签；置顶、展开、宽度与隐藏列存本机 `localStorage`（`invoicehub.workspace.v1`，仅界面偏好）；`clampSidebar` 限制 220—460px 且内容区至少 620px。 | `HomeView.vue`、`WorkspaceSidebar.vue`、`DirectoryInvoices.vue`、`App.vue`。 |
| `frontend/src/components/WorkspaceSidebar.vue` | 工作区侧栏：`InvoiceHub ⌄` 菜单（刷新公司清单、发票标签、返回经典界面）、添加公司资料夹、置顶区、公司 › 项目 / 六类目录树（项目在展开时才读取；监控中目录带绿点；缺失目录灰显）、右键 / 行尾 ⋯ / Shift+F10 菜单（打开、置顶、选择以进行比较、与已选项进行比较，无勾稽关系或不同公司时禁用并说明）、已选时可比较的行直接显示“⇄ 比较”、悬停名片（全名与路径）、可拖动调宽的分隔条（键盘左右键、Home/双击复位、到限位提示）与底部监控状态。 | `relations.ts`；`/api/v1/companies/{id}/projects`。 |
| `frontend/src/relations.ts` | 同一公司可勾稽的四组目录（抵扣、进销存、应付、应收）与 `relationFor`，以及可做同号检查的发票目录 `INVOICE_DIRS` 与 `SAME_NUMBER`；只用于提供后端接受的组合，不做任何计算。 | `CompanyCompare.vue`、`WorkspaceSidebar.vue`。 |
| `frontend/src/components/CompanyPanel.vue` | 公司标签：名称、纳税人身份与资料夹路径，页头快捷操作（打开文件夹、公司设置、移除/删除公司）与失效根目录提示，目录 / 发票账簿 / 项目 / 勾稽 / 凭证草稿 / 工资社保 / 设置七个分区；`v-show` 保留各分区状态，账簿、项目、勾稽、凭证草稿与工资社保首次打开才加载。 | 由 `HomeView.vue` 渲染；复用 `CompanyDeleteModal.vue`。 |
| `frontend/src/components/DirectoryPanel.vue` | 目录标签：子目录状态、是否最新、上次汇总、打开文件夹、重新检查与“设为监控目录”，下方按目录功能指向渲染发票列表 / 属期核对 / 银行版式 / 只读工资社保。 | `/api/v1/companies/{id}/directories`、`folders/{key}/open`；`DirectoryInvoices.vue`。 |
| `frontend/src/components/DirectoryInvoices.vue` | 目录发票列表（上次投影；非监控目录只读）：全部显示列居中对齐并限制购销方/项目单行最大宽度（悬停完整 `title`）；按 `effectiveFolderRole` 适配标准与自定义目录提示和项目列；支持默认 `workspace` 多词搜索、搜索范围切换（全字段/购销方/购买方/销方票号/文件名）、重复发票与未打标签筛选、可折叠高级筛选栏（日期区间/金额区间/税率/票种/业务/识别状态/项目）、开票时间与开票金额双向排序、一键重置筛选；提供「显示列」菜单、右键表头与一键恢复隐藏列（按 `dirKey` 持久化）；标签色点列，右键 / Shift+F10 打标签（活动监控目录单行另提供预览原票/打开原文件/在文件夹中显示，非监控目录严格隐藏）；监控目录且非临时结果时有勾选列与全选筛选结果；删除后保留逐文件结果面板；勾选预览使用 `SourcePreview.vue`，迟到列表 / 全选不覆盖新状态。 | `/api/v1/companies/{id}/directories/{key}/invoices`、`invoice-tags`；`DirectorySelectionBar.vue`、`stores/workspace.ts`。 |
| `frontend/src/components/DirectorySelectionBar.vue` | 勾选底部操作条与宽弹窗合计详情：张数、三项金额、按开票项目+明细税率分组及规格型号/单位/数量/算术与加权均价明细、来源发票跳转预览、关键字与税率筛选（不改变顶部勾选总额）均来自 `selection-summary`；“预览”把完整选择交给目录页的共用原票面板；打印（先开窗再填 `print-jobs` 的地址）、开具入库单（会话交接到单据页，最多 1000 条）、删除所选（`trash-jobs` 预备清单 → 条内确认 → 响应丢失只读执行日志），取消勾选与全选筛选结果。 | `/api/v1/invoices/selection-summary`、`print-jobs`、`trash-jobs*`、`WsModal.vue`。 |
| `frontend/src/components/WatchSwitchConfirm.vue` | “设为监控目录”确认：说明只监控一个目录，确认后调用 `PUT /api/v1/settings` 并刷新系统快照与公司清单。 | `CompanyDirectories.vue`、`DirectoryPanel.vue`。 |
| `frontend/src/components/CompanyCreateForm.vue` | 登记已有资料夹 / 从零新建向导：独立原生选择只填草稿；登记已有资料夹展示检测到的六类候选并列出根内其它子目录供勾选一并导入；新建支持按需勾选标准子目录子集与附带自定义子目录，计划 / 显式确认 / 未知只 GET；纳税人不默认。 | `stores/companies.ts::create/planSetup/confirmSetup/getSetup`。 |
| `frontend/src/components/CompanyDeleteModal.vue` | 公司级移除与回收站删除双模式弹窗：默认「仅从工作区清单移除」（零文件改动），切换「移入系统回收站并移出清单」时先加载 `/trash-preview` 统计与外部目录隔离警示并要求勾选确认，绝不永久删除。 | `stores/companies.ts`（`remove`/`previewTrashCompany`/`trashCompany`）；由 `WorkspaceSidebar.vue`、`CompanyPanel.vue`、`CompanySettings.vue` 复用。 |
| `frontend/src/components/CompanyDirectories.vue` | 公司的子目录表（含默认槽位与自定义/外部导入目录、功能指向标签、状态、上次汇总、是否最新）、补建预览与确认、新建/导入/恢复/重命名指向/移除与回收站弹窗入口、设为监控目录；操作列包裹 `.overview-table-wrap` 并支持按钮换行防裁切。 | `/api/v1/companies/{id}/directories`、`subdirs/*`、`folders/*`；`WatchSwitchConfirm.vue`、`CompanyFolderCreateModal.vue`、`CompanyFolderEditModal.vue`、`CompanyFolderDeleteModal.vue`。 |
| `frontend/src/components/CompanyFolderCreateModal.vue` | 新建空文件夹（先预览路径与角色、带 `plan_hash` 确认）、导入已有文件夹（展示根内未登记候选并支持原生目录选择器跨路径导入）与恢复已隐藏默认目录的三页签 `WsModal`。 | `stores/companies.ts`（`discoverFolders`/`previewCreateFolder`/`createFolder`/`importFolder`/`restoreFolder`/`pickFolderDirectory`）；由 `WorkspaceSidebar.vue`、`CompanyDirectories.vue` 复用。 |
| `frontend/src/components/CompanyFolderEditModal.vue` | 重命名与功能指向弹窗：修改显示名、调整自定义目录基准角色、可选同步重命名硬盘实际目录（监控中或缺失时禁用并提示）以及根内自定义目录一键二次确认晋升为主标准槽位。 | `stores/companies.ts`（`updateFolder`/`promoteFolder`）；由 `WorkspaceSidebar.vue`、`CompanyDirectories.vue`、`DirectoryPanel.vue` 复用。 |
| `frontend/src/components/CompanyFolderDeleteModal.vue` | 移除与删除双模式弹窗：默认「仅从工作区移除 / 隐藏默认目录」（零文件改动），切换「移入系统回收站 / 废纸篓」时先加载 `/trash/preview` 文件数/字节数与外部路径警示并要求勾选确认，绝不执行永久删除。 | `stores/companies.ts`（`removeFolder`/`previewTrashFolder`/`trashFolder`）；由 `WorkspaceSidebar.vue`、`CompanyDirectories.vue`、`DirectoryPanel.vue` 复用。 |
| `frontend/src/components/CompanyLedger.vue` | 公司发票账簿：粒度与期间筛选、票面口径说明、守恒校验（成立时收起、任一不成立时展开并标红）、提示、分期表与合计、未计入的发票。 | `/api/v1/companies/{id}/ledger`。 |
| `frontend/src/components/CompanyBankLedger.vue` | 公司账簿的“银行流水”区：目录不可用 / 无对账单的说明、余额校验（成立时收起、不成立时展开标红）、对账单问题、按账户的分期表（缺月行标红、余额显示“—”）与来源计数。 | 由 `CompanyLedger.vue` 渲染 `ledger.bank`。 |
| `frontend/src/components/CompanyCompare.vue` | “勾稽”外壳（公司标签的“勾稽”分区与侧栏打开的 ⇄ 比较标签共用，`relation` 预选关系；提供类目聚焦，渲染明细抽屉与并排原始记录，重新核对时清除聚焦）：关系选择（成本发票 ⇄ 进项抵扣、成本发票 ⇄ 开具发票、成本 / 开具发票 ⇄ 银行流水，切换即重新核对）与期间、口径说明、核对校验（不成立时展开标红）、提示，再按关系交给结果组件。 | `/api/v1/companies/{id}/compare`。 |
| `frontend/src/compareFocus.ts` | 比较明细的注入键与类型（WS-04）：结果组件把点到的类目（标签、`record_ids`、`steps`）交给比较页。 | `CompanyCompare.vue` provide；各结果组件 inject。 |
| `frontend/src/components/CompareDrawer.vue` | 类目明细抽屉：来源条数与后端计算过程，打开时焦点到关闭按钮，Esc 关闭。 | 由 `CompanyCompare.vue` 渲染。 |
| `frontend/src/components/CompanySameNumber.vue` | 同号检查标签：说明口径、校验、提示、同号发票表（疑似重复 / 双方同一张票，金额或销售方不同标红）；点号码打开明细抽屉并收窄并排原始记录。 | `/api/v1/companies/{id}/same-number`；`CompareSources.vue`、`CompareDrawer.vue`；由 `HomeView.vue` 渲染。 |
| `frontend/src/components/CompanyPayroll.vue` | 公司标签“工资社保”分区：电子税务局两行表头版面、后端核对结果、按月确认 / 取消确认、手工录入一个月、人员明细默认脱敏可临时显示原值、未识别文件提示。 | `/api/v1/companies/{id}/payroll`；由 `CompanyPanel.vue` 渲染。 |
| `frontend/src/components/PeriodFolderCheck.vue` | 进项抵扣 / 银行流水目录标签的“属期文件夹核对”：可能放错与未归属文件、逐行选目标（建议 / 新建）、计划 → 确认 → 逐文件结果，确认响应丢失只读日志。 | `/api/v1/companies/{id}/period-folders*`；由 `DirectoryPanel.vue` 渲染。 |
| `frontend/src/components/CompareSources.vue` | 两个目录的原始记录并排（`records.a/b`）；有聚焦类目时两边只留其 `record_ids`，可“显示全部”；后端带 `preview` 的记录（监控目录）有“原票”，打开 `SourcePreview.vue`。 | 由 `CompanyCompare.vue` 渲染。 |
| `frontend/src/components/SourcePreview.vue` | 目录勾选与比较记录共用原票面板：创建 `preview-jobs`，名称每组最多 100 项且能按序号访问完整队列，当前文件缩略图每组最多 12 页、大图与翻页；XML 显示纯文本、可取消读取且丢弃迟到正文；打开期间续租，`404/410` 重建并保留文件与页码，图片 / XML 持续失败的立即恢复有界。 | `/api/v1/invoices/preview-jobs*`；由 `DirectoryInvoices.vue` 或 `CompareSources.vue` 打开。 |
| `frontend/src/components/CompanyDeductionResult.vue` | 抵扣核对结果：各所属期表、清单有目录无、已勾选并对上（税额不一致标红）、目录有清单无、重复勾选与未识别文件。 | 由 `CompanyCompare.vue` 渲染。 |
| `frontend/src/components/CompanyInventoryResult.vue` | 进销存结果：品类表（明细科目编码，期初/购入/销售/成本/期末，卖超与“进项和期初中没有”标红），品类前的 ▸ 在同一列下展开规格行（只有购入、销售与净增，期初与成本显示 —），“逐月”在品类下展开整行明细（加权单价与说明），合计、未计入期初的账套明细与未计入的明细行。 | 由 `CompanyCompare.vue` 渲染。 |
| `frontend/src/components/CompanySettlementResult.vue` | 往来核对结果：往来单位余额表（“明细”整行展开未对上发票与未逐笔对应流水）、逐笔对应、红字发票、户名不唯一、非发票流水（折叠）与未识别发票。 | 由 `CompanyCompare.vue` 渲染。 |
| `frontend/src/components/CompanyProjects.vue` | “项目”分区（项目标签以 `focus` 标出该项目并列出各期）：粒度与期间、与账簿一致的校验、项目汇总表（含重命名按钮与点击筛行）、全量发票的项目归属调整表（支持来源/项目/关键字筛选、调整备注识别发票、移出未归属与恢复备注），只提交改动并带 revision，冲突时刷新提示。 | `/api/v1/companies/{id}/projects*`、`ProjectRenameModal.vue`。 |
| `frontend/src/components/ProjectRenameModal.vue` | 项目重命名/合并预览确认弹窗：校验名称、先预览受影响人工/备注发票数与关联服务成本条数，再带 `preview_hash` 确认保存，不改动源发票。 | 由 `CompanyProjects.vue`、`WorkspaceSidebar.vue` 复用。 |
| `frontend/src/components/CompanyVouchers.vue` | “凭证草稿”分区：选择审核表与月份、只看有问题的；每张凭证一张卡片，逐格编辑摘要 / 科目编码 / 借贷 / 供应商，输入时显示借贷合计（只作显示），审核下拉（待审核 / 通过 / 不导入）；每张凭证可改所属期与记账日期（改月时日期移到月末并提示重新编号）；草稿核对表折叠只读显示；发票凭证的原始单据与同期 / 跨期、“改记入期”；“生成草稿…”面板（起止年月、统一记月末、序时账读回与科目表快照，结果列出沿用 / 需重审 / 新增 / 消失）；“导出已审核…”面板列出各月通过张数、可填账套已用到的号、必填制单人，确认后导出并逐项显示结果（有未保存改动时禁用）；保存只提交改动行、审核状态与所属期 / 日期并带 revision，冲突时刷新提示，审核通过被拒时保留改动并在凭证旁列出后端原因。 | `/api/v1/companies/{id}/voucher-drafts*`。 |
| `frontend/src/components/InvoiceTagsEditor.vue` | 发票标签管理：颜色、名称、意义的增删改，整表保存带 revision，删除时说明会移除已打标记，冲突时刷新；提供“更新使用计数”忙态与 toast 反馈。 | `stores/tags.ts`，`/api/v1/invoice-tags`；首页“发票标签”标签与 `WorkspaceSettings.vue` `#tags` 分类。 |
| `frontend/src/settingsHelpers.ts` | 原生设置中心共享纯辅助函数：复用设置注册表进行路由哈希解析、偏好归一化、监控/触发/关闭方式中文标签、目录短名与隐藏列中文映射、桌面宿主桥判断、皮肤色卡与剪贴板回退。 | `WorkspaceSettings.vue` 及 `Settings*Panel.vue`。 |
| `frontend/src/components/WorkspaceSettings.vue` | 全局原生 Vue 设置中心（WS-13，零 `iframe`，单滚动容器）：[设置注册表](../SETTINGS_ARCHITECTURE_DESIGN.md#sections)驱动的吸顶侧栏/窄屏横栏与键盘导航、路由哈希与左栏 `↑` 激活、去代码块化中文概览与快捷直达、并行聚合读取（单据使用 `selection_only=true`）与 SSE 静默刷新。 | `WorkspaceModule.vue`、`App.vue`、`InvoiceTagsEditor.vue` 及 12 个 `Settings*Panel.vue`。 |
| `frontend/src/components/SettingsPathsPanel.vue` | 设置 › 发票目录：`watch_dir` 未保存草稿保护/原生选择器/检查/保存、最近目录管理、一键规范重命名发票文件（含跳过原因中文映射），以及默认折叠的汇总产物路径清单。 | `/api/v1/settings*`；由 `WorkspaceSettings.vue` 挂载。 |
| `frontend/src/components/SettingsRuntimePanel.vue` | 设置 › 运行与监控：本地服务与独立监控中文状态、监控启停/重建/打开日志与运行目录、外部宿主只读保护、复用 `ShutdownDialog.vue` 的独立关闭入口，以及默认折叠的进程 PID/锁文件/心跳详情。 | `/api/v1/bridge/*`、`ShutdownDialog.vue`；由 `WorkspaceSettings.vue` 挂载。 |
| `frontend/src/components/SettingsDocumentsPanel.vue` | 设置 › 单据设置：出库发票目录草稿保护/选择器/保存/历史，以及入/出库默认信息分块独立草稿保存（无顶部路径墙）。 | `/api/v1/documents/*`；由 `WorkspaceSettings.vue` 挂载。 |
| `frontend/src/components/SettingsAppearancePanel.vue` | 设置 › 外观与图标：4 款内置应用图标切换与 favicon 更新、皮肤列表与工作区隔离标注、预加载校验后启用/重置、无代码标签恢复提示及 `WsModal` 原生 ZIP 皮肤导入/替换弹窗。 | `/api/v1/app-icon`、`/api/v1/skins*`、`appearance.ts`、`WsModal.vue`；由 `WorkspaceSettings.vue` 挂载。 |
| `frontend/src/components/SettingsPreferencesPanel.vue` | 设置 › 界面与偏好：系统正文字体预设/字号/自定义本机字体实时预览与一键恢复、底部常驻横向滚动条开关、长路径显示、成本页行数、工作区隐藏列与侧栏布局一键恢复、单据重复策略、关闭方式、启动方式平台守卫、打印弹窗许可与自动检查更新。 | `/api/v1/preferences`、`stores/workspace.ts`、`typography.ts`；由 `WorkspaceSettings.vue` 挂载。 |
| `frontend/src/components/SettingsTemporaryPanel.vue` | 设置 › 临时识别：每批上限（1–50）与自动打开结果草稿保护及保存。 | `/api/v1/temporary-recognition/settings`；由 `WorkspaceSettings.vue` 挂载。 |
| `frontend/src/components/SettingsCompaniesPanel.vue` | 设置 › 公司配置总览：遵守多公司隔离红线的只读状态索引（监控身份、纳税人身份、文件夹可用性与目录就绪度），提供添加公司与一键直达单公司档案/成本 V2/做账凭证入口。 | `stores/companies.ts`、`stores/workspace.ts`、`stores/modules.ts`；由 `WorkspaceSettings.vue` 挂载。 |
| `frontend/src/components/SettingsOcrPanel.vue` | 设置 › OCR 识别：原生完整编辑 PaddleOCR 官方 API / 自建服务 / 停用模式、服务地址、超时（3—120 秒）、Access Token 录入与清除、云端隐私确认、按公司勾选启用云端 OCR，以及从偏好归位的 OCR 默认候选目录。 | `/api/v1/ocr/settings\|pick-folder\|open-log-dir`、`/api/v1/preferences`、`stores/companies.ts`；由 `WorkspaceSettings.vue` 挂载。 |
| `frontend/src/components/SettingsSourcesPanel.vue` | 设置 › 服务器与缓存：集中管理挂载共享/SFTP 只读来源、SSH 主机指纹核对信任、通过 `SourceCredentialEditor.vue` 管理 SFTP 系统凭据、单源离线缓存上限（64 MiB—10 GiB）、保留目录范围的两步 `settings/preview` + `confirm: true` 保存与未知写入锁定、手动核对/全重建任务、`SourceBindingStatus.vue` 模块接入态、默认折叠技术详情、清空离线缓存与 `WsModal` 确认移除。 | `/api/v1/sources*`、`stores/sources.ts`、`stores/companies.ts`、`SourceCredentialEditor.vue`、`SourceBindingStatus.vue`、`WsModal.vue`；由 `WorkspaceSettings.vue` 挂载。 |
| `frontend/src/components/SettingsDiagnosticsPanel.vue` | 设置 › 诊断与支持：控件优先呈现配置健康检查、支持包导出、诊断摘要复制与系统浏览器打开 `/backend`；内部路径清单与原始 `<pre>` 诊断文本收入默认折叠披露区。 | `/api/v1/diagnostics/*`、`/api/v1/settings/open-local-page`；由 `WorkspaceSettings.vue` 挂载。 |
| `frontend/src/components/SettingsAboutPanel.vue` | 设置 › 关于与更新：版本/平台标识与默认折叠技术详情、外链（官网/GitHub/更新日志/前往下载）与反馈弹窗触发、手工检查更新并即时同步 `stores/system.ts`、macOS/Tauri 委托安装更新与降级提示。 | `/api/v1/about*`、`/api/v1/update/*`、`/api/v1/settings/open-local-page`；由 `WorkspaceSettings.vue` 挂载。 |
| `frontend/tests/settings.spec.ts` | WS-13 原生设置中心组件回归：零 `iframe`、15 项分组（含 N1 Agent 分组与关键词筛选）键盘导航、去代码块化结构断言（零裸露 `<code>` / 顶部 KV 墙 / 未折叠 `<pre>`）、目录/单据/OCR/服务器（含两步 `settings/preview` + `confirm: true`、SFTP 只写凭据保存/撤销/503 不可用、未知 PATCH 锁定只读重查、内容核验与全重建）/税务知识库（CAS/409/清理/种子/探测）交互、工作区滚动条/隐藏列/侧栏重置、公司总览直达、偏好↔运行关闭联动、图标/皮肤导入、诊断支持包与关于更新。 | Vitest + Vue Test Utils；守护 `WorkspaceSettings.vue`、`Settings*Panel.vue`、`SourceCredentialEditor.vue`、`SourceBindingStatus.vue`、`ShutdownDialog.vue`、`stores/workspace.ts`。 |
| `frontend/src/stores/tags.ts` | 标签定义的 Pinia store：读取、整表保存（带 revision，冲突时重读）与按 id 查找。 | `InvoiceTagsEditor.vue`、`DirectoryInvoices.vue`。 |
| `frontend/src/components/CompanySettings.vue` | 公司名称、根目录重定位（支持原生目录选择器与打开目录）、可选安全硬盘重命名（同步迁移手改覆盖）、六类相对目录映射（含 `baseSubdirs` 防覆盖基线）、纳税人身份生效期以及可选税务画像三字段（`region_code` / `accounting_standard` / `industry`）编辑，并调用 `CompanyDeleteModal.vue` 执行移除或移入系统回收站；只在切换公司时重置草稿；显示成本汇总表是否已按新身份重写。 | `stores/companies.ts::update/remove/openCompanyRoot/pickFolderDirectory`；`CompanyDeleteModal.vue`。 |
| `frontend/src/styles.css` | 共用经典皮肤变量的外框 / 表单 / 浮层样式、模块列、工作区侧栏与标签、窄屏布局（900px 以下侧栏改抽屉，640px 以下模块列横排）。 | 仅作用于 `/workspace`。 |
| `frontend/tests/directory-preview.spec.ts` | WS-01 目录排序与勾选原票、101 个文件的窗口 / 跳转、XML 纯文本与迟到正文、持续失效恢复、监控切换。 | Vitest + Vue Test Utils；相邻比较预览仍由 `companies.spec.ts` 覆盖。 |
| `frontend/tests/company-folders.spec.ts` | 自定义与默认文件夹 UI 及按角色分发回归：新建预览/确认、根内候选与原生选择器外部导入、隐藏默认目录恢复、监控改名保护与晋升确认、移除/回收站双模式预览校验、侧栏隐藏过滤、`DirectoryPanel` 按角色挂载银行版式/属期/只读社保及保存改名自动关窗与注销关闭标签页。 | Vitest + Vue Test Utils；守护 `CompanyFolder*Modal.vue`、`DirectoryPanel.vue`、`WorkspaceSidebar.vue`、`stores/workspace.ts`。 |
| `frontend/tests/workspace-crud-search.spec.ts` | Phase 1 公司级 CRUD 与单目录深度查询前端回归：`CompanyDeleteModal` 双模式移除/预览回收站、`CompanyCreateForm` 自建可选标准/自定义目录与导入 `extra_folders`、`CompanySettings` 重定位与硬盘改名、`DirectoryInvoices` 自定义目录角色同步、多词搜索、高级筛选、金额排序、重置与非监控目录只读门禁。 | Vitest + Vue Test Utils；守护 `CompanyDeleteModal.vue`、`CompanyCreateForm.vue`、`CompanySettings.vue`、`DirectoryInvoices.vue`。 |
| `frontend/tests/company-setup.spec.ts` | WS-02 原生选择重复 / 取消 / 迟到、从零向导先计划后确认、确认失联只 GET、映射只保存改动引用、目录选择 / 旧路径 / 监控确认失效与未保存项目草稿保护。 | Vitest + Vue Test Utils；服务端文件系统边界由 `test_company_setup.py` 覆盖。 |
| `frontend/tests/client.spec.ts` | 请求封装的成功、错误、`ok:false`、请求体与超时测试。 | Vitest + happy-dom。 |
| `frontend/tests/companies.spec.ts` | 公司标签：侧栏列出公司并默认打开监控中的公司、新建带 revision 且不假定纳税人身份、版本冲突后重新读取、补建必须先预览并发送 `plan_hash`、预览过期要求重新预览、守恒校验失败标红且展开、非监控目录只读、金额分组。 | Vitest + Vue Test Utils，桩接 `fetch`。 |
| `frontend/tests/selection-summary-and-refresh.spec.ts` | 勾选合计详情宽弹窗（开票项目/规格型号/均价明细、关键字与税率筛选不改变顶部总额、来源发票预览）、非监控目录按需读取数据并重载、`.voucher-list button` 防压缩防重叠样式守护。 | Vitest + Vue Test Utils。 |
| `frontend/tests/project-management.spec.ts` | 项目人工归属调整（含备注识别发票改派与显式移出未归属）、项目重命名/合并与服务成本联动预览确认、非监控目录批量调整项目归属。 | Vitest + Vue Test Utils。 |
| `frontend/tests/app.spec.ts` | 外框与首页（WS-01）：无公司时的起始页与 health、旧路径重定向、未迁移模块链接经典页面、刷新失败保留快照；侧栏节点打开为标签且不重复、隐藏标签保持挂载、全部关闭后停在起始页、项目展开时才读取、Shift+F10 菜单置顶并写入本机偏好、同公司有勾稽关系才可比较（无关系与不同公司禁用并说明）并以预选关系打开 ⇄ 标签、双击 `hi.` 只重载当前标签、侧栏宽度限位。 | Vitest + Vue Test Utils，桩接 `fetch`。 |
| `web/static/app/index.html` | 提交的构建外壳，引用带 `?v=` 的资源。 | 由 `/workspace/*` 以 no-store 返回并按请求注入活动皮肤，恢复入口跳过；不手改。 |
| `web/static/app/assets/app.js` | 提交的 Vue 应用 bundle（含 Vue/Pinia/Vue Router）。 | `?v=` 存在时按 immutable 缓存；CI 校验与源码构建逐字节一致。 |
| `web/static/app/assets/app.css` | 提交的工作区样式。 | 同上。 |

## 16. 内置皮肤资产

`web/static/skins/website-dark/skin.json` 声明只读 Dark 深色 `1.0.0`；`web/static/skins/website-dark/skin.css` 以官网墨黑/荧光/灰白覆盖既有选择器并保留纸质预览原色；`web/static/skins/website-dark/asset-sources.json` 记录原创 CSS 来源与许可，不增加任何外部资源。三者与 SkinService、明暗控件及皮肤恢复契约同步。

| 文件 | 职责与关系 |
|---|---|
| `web/static/skins/animal-island/skin.json` | 内置 Animal Island 2.2.0 清单，与 SkinService 版本和静态契约同步。 |
| `web/static/skins/animal-island/skin.css` | 仅覆盖既有变量和选择器；引用同包字体、纹理；经典裸元素与 `.shell` 使用 `:where(body:not([data-page="workspace"]))` 零特异度隔离工作区，工作区使用纸纹、渐隐叶片和本地标题字体，经典首页 `.watch-dir-history__label` 用深棕 `#5a3b24`。 |
| `web/static/skins/animal-island/asset-sources.json` | 字体和原创纹理的来源/许可记录。 |
| `web/static/skins/animal-island/fonts/noto-sans-sc-ui.woff2` | 本地 UI 字体子集；仅由 skin.css 相对引用。 |
| `web/static/skins/animal-island/fonts/nunito-ui.woff2` | 本地拉丁 UI 字体子集；仅由 skin.css 相对引用。 |
| `web/static/skins/animal-island/fonts/zen-maru-ui-400.woff2` | 本地常规字重子集。 |
| `web/static/skins/animal-island/fonts/zen-maru-ui-700.woff2` | 本地粗体字重子集。 |
| `web/static/skins/animal-island/fonts/OFL-Nunito.txt` | Nunito 字体 SIL OFL 1.1 独立许可原文；随对应字体子集一同分发。 |
| `web/static/skins/animal-island/fonts/OFL-ZenMaruGothic.txt` | Zen Maru Gothic 字体 SIL OFL 1.1 独立许可原文；随对应字体子集一同分发。 |
| `web/static/skins/animal-island/fonts/OFL-NotoSansSC.txt` | Noto Sans SC 字体 SIL OFL 1.1 独立许可原文；随对应字体子集一同分发。 |
| `web/static/skins/animal-island/textures/leaf-confetti.png` | 原创叶片纹理；不能替换为未授权游戏素材。 |
| `web/static/skins/animal-island/textures/paper-grain.png` | 原创纸张纹理；由 skin.css 相对引用。 |
| 文件 | 职责 | 关联资源 |
|---|---|---|
| `web/static/skins/ink-pulse/skin.json` | 内置 Ink Pulse `1.5.0` manifest。 | 与 SkinService 内置版本和静态契约同步。 |
| `web/static/skins/ink-pulse/skin.css` | 分类、勾选详情、成本明细和关闭弹窗的深色印刷皮肤覆盖；经典裸元素与 `.shell` 使用 `:where(body:not([data-page="workspace"]))` 零特异度隔离工作区，工作区恢复本地墨场、喷墨蒙版和低对比印刷纹理。 | 不改变业务 DOM；装饰层位于 Vue 应用后方，不覆盖按钮、数字或票面；必须保留 `?no_skin=1`。 |
| `web/static/skins/ink-pulse/asset-sources.json` | Ink Pulse 字体和原创纹理来源/许可。 | 发布与皮肤安全审查使用。 |
| `web/static/skins/ink-pulse/fonts/OFL-DelaGothicOne.txt` | Dela Gothic One OFL 许可。 | 与对应本地字体文件一起分发。 |
| `web/static/skins/ink-pulse/fonts/OFL-ZCOOLKuaiLe.txt` | ZCOOL KuaiLe OFL 许可。 | 与对应本地字体文件一起分发。 |
| `web/static/skins/ink-pulse/fonts/dela-gothic-one-latin.woff` | 本地拉丁显示字体。 | 只由 skin.css 包内相对引用。 |
| `web/static/skins/ink-pulse/fonts/zcool-kuaile-ui.woff` | 本地 UI 字体子集。 | 只由 skin.css 包内相对引用。 |
| `web/static/skins/ink-pulse/textures/ink-field-v1.webp` | 原创墨场背景纹理。 | 包内静态资源，无远程依赖。 |
| `web/static/skins/ink-pulse/textures/ink-splatter-atlas-v1.png` | 原创喷墨纹理图集。 | 包内静态资源，无官方游戏素材。 |
| `web/static/skins/ink-pulse/textures/panel-print-v1.webp` | 原创面板印刷纹理。 | 包内静态资源，无远程依赖。 |

## 17. HTML 页面

| 文件 | 页面/消费者 | 主要关系 |
|---|---|---|
| `web/templates/base_head.html` | 当前未作为所有页面的运行时 include。 | 保存公共 CSS 片段，但真实模板仍独立维护版本参数。 |
| `web/templates/index.html` | `/` 首页。 | 引用 common、page-index、两份 CSS；真实表格和勾选合计 DOM。 |
| `web/templates/invoice_print.html` | `/invoices/print/{job_id}`。 | no-store 的受控打印页，只消费已创建 print job 的分页 URL。 |
| `web/templates/costs.html` | `/costs`。 | 引用 page-costs；标签与成本工作簿 sheet 对应。 |
| `web/templates/detail.html` | `/invoices/{invoice_key}`。 | bootstrap 注入 invoiceKey，page-detail 拉取数据。 |
| `web/templates/documents.html` | `/documents`。 | page-documents 管理入库/出库预览和目录草稿。 |
| `web/templates/ocr.html` | `/ocr`。 | 展示当前 OCR 未内置状态和候选文件入口。 |
| `web/templates/consistency.html` | `/consistency`。 | page-consistency 展示多格式冲突。 |
| `web/templates/settings.html` | `/settings`。 | page-settings 和 settings-actions；提供 `?no_skin=1` 恢复入口。 |
| `web/templates/skins.html` | `/skins`。 | page-skins 提供 ZIP 导入/替换/启用。 |
| `web/templates/bookkeeping.html` | `/bookkeeping`。 | W8/W9 人审、映射、账套和批次视图。 |
| `web/templates/backend.html` | `/backend` 高级诊断。 | 不注入皮肤；内联请求 health/settings/bridge，不出现在普通首要导航。 |

## 17.1 独立产品官网

| 文件 | 职责与入口 | 关系与修改影响 |
|---|---|---|
| `website/index.html` | Hi 品牌官网、发票/成本/单据/工具四视图、功能动效、开源入口与 FAQ。 | 独立静态页面，不替换业务 WebUI；资源使用独立版本参数。 |
| `website/style.css` | 官网排版、色彩、响应式、表格和 dialog。 | 桌面/手机、焦点、滚动与减少动态效果需浏览器验收。 |
| `website/app.js` | 页面内筛选、合计、成本、CSV、预览翻页/放大、打印动画、明细 TSV、单据行数与工具交互。 | 消费合成数据和图标；本地 `/website/` 模式显示返回工作台，不请求生产 API，不写业务投影。 |
| `website/demo-data.js` | 固定合成票头/明细、整数分金额、同票去重、打印候选、分组与税额概念换算。 | Node 合同守护，不能替代生产算法或发票真值。 |
| `website/paper-scene.js` | 五层原创 Canvas 票纸/标签独立展开、归拢及有界调度。 | 只命中票据区域，支持键盘/触屏、屏外/后台/静止停止与减少动态效果。 |
| `website/assets/mark.svg` | 原创 h/i 字母 favicon。 | 只用于官网，不改变软件图标偏好或桌面 surface。 |
| `website/assets/display.woff` | 本地 Dela Gothic One Latin 字体。 | 来自仓库已许可字体，配合字体许可证分发。 |
| `website/assets/OFL-DelaGothicOne.txt` | 官网展示字体的 SIL OFL 许可。 | 与字体一起保留。 |
| `website/assets/icons.js` | 精选 Lucide 节点的生成文件。 | app.js 生成 SVG 图标；源码入口采用 GitFork 通用图标。 |
| `website/assets/LICENSE-lucide` | Lucide ISC 许可。 | 与精选图标一起保留。 |
| `website/scripts/vendor-icons.cjs` | 从显式已安装 Lucide 包机械生成精选图标。 | 不自动下载依赖；生成 icons.js 与许可。 |
| `website/scripts/preview.cjs` | 可选的 Node loopback 静态预览。 | 只提供官网目录，不复用或改变业务固定端口；不用于生产。 |
| `website/tests/demo.test.cjs` | 去重、明细边界、打印缺 PDF 阻断、换算分位、图层调度及资源/链接契约。 | Node 内置测试，不依赖 Python 或业务运行态；不替代浏览器截图。 |
| `website/README.md` | 官网运行、维护、验证假设与未覆盖项。 | 明确直接打开 HTML、可选预览和独立部署边界。 |
| `website/ASSETS.md` | 原创视觉与第三方图标/字体的来源、许可和生成方式。 | 新资源必须同步登记，不引入业务资料。 |

## 18. 生成物与非源码边界

以下路径不逐文件登记，因为它们是可变运行态或本机资产：

- `runtime/`、`运行状态/`：SQLite、PID、state、日志、偏好、皮肤和 TargetProfile 档案。
- `dist/`：core 构建产物。
- `发票文件/*.pdf|*.ofd|*.xml`：源业务发票。
- `发票文件/成本发票明细.csv`、`成本发票汇总.xlsx`、`成本开票状态.json`：成本投影。
- `.venv/`、`__pycache__/`、`.pytest_cache*`：开发缓存。
- 根目录 `.lnk`、`.playwright-cli/`、`ink-pulse/`、`ink-pulse.zip`、`output/`：当前本机验收或皮肤资产，不属于本架构基线。

这些内容不得被 `git add .`、发布构建或文档示例意外带入。


## 19. 相关入口

- [开发架构总入口](../DEVELOPMENT_ARCHITECTURE.md)
- [平台架构](PLATFORM_ARCHITECTURE.md)
- [接口与运行流程](INTERFACES_AND_FLOWS.md)
- [数据结构与算法](DATA_AND_ALGORITHMS.md)
- [Agent 任务导航](AGENT_TASK_MAP.md)
- [注释与设计原因地图](COMMENT_RATIONALE_MAP.md)

## README 产品展示与使用说明

| 文件 | 职责与约束 |
|---|---|
| `docs/USER_GUIDE.md` | 面向使用者的目录、汇总、成本、单据、监控及外观恢复说明；README 的详细操作入口。 |
| `docs/screenshots/README.md` | 十三张 `v1.2.0` 候选版脱敏合成示例截图（7 张更新 + 6 张新增）的来源、覆盖模块与脱敏核查说明；不保存原始业务 DOM。 |
| `docs/screenshots/invoicehub-workspace-home.png` | `v1.2.0` 极简细线台账「公司总览」与五柱工作区导航脱敏示例截图。 |
| `docs/screenshots/invoicehub-home-workbench.png` | `v1.2.0` 首页双栏工作台（Markdown 日程待办、截止提醒与 12366 办税日历联动）脱敏示例截图。 |
| `docs/screenshots/invoicehub-visual-guide.png` | `v1.2.0` 全系统可视化交互导览弹窗（`VisualAtlas` 9 模块业务流图与热点图解）脱敏示例截图。 |
| `docs/screenshots/invoicehub-original-preview.png` | `v1.2.0` 新版发票目录与原始电子发票侧滑高清预览脱敏示例截图（合成带水印电子专票 PDF）。 |
| `docs/screenshots/invoicehub-global-search.png` | `v1.2.0` 跨公司全局检索（`⌘K / Ctrl+K`，WS-11）双公司命中脱敏示例截图。 |
| `docs/screenshots/invoicehub-file-browser.png` | `v1.2.0` 通用文件浏览与无覆盖导入（WS-12）脱敏示例截图。 |
| `docs/screenshots/invoicehub-bank-workspace.png` | `v1.2.0` 独立银行流水四页签工作台与余额链校验脱敏示例截图。 |
| `docs/screenshots/invoicehub-month-review.png` | `v1.2.0` 独立全宽「月度资料核对」多月完整度矩阵脱敏示例截图。 |
| `docs/screenshots/invoicehub-reconciliation.png` | `v1.2.0` 成本发票与开具发票进销存账目核对脱敏示例截图。 |
| `docs/screenshots/invoicehub-cost-v2.png` | `v1.2.0` 成本分析 V2 统一台账与核对脱敏示例截图。 |
| `docs/screenshots/invoicehub-vouchers.png` | `v1.2.0` 凭证草稿审核、借贷平衡校验与导出脱敏示例截图。 |
| `docs/screenshots/invoicehub-tax-kb.png` | `v1.2.0` 免登录税务知识库双栏阅读器与结构化导读脱敏示例截图。 |
| `docs/screenshots/invoicehub-agent-mcp.png` | `v1.2.0` 本机只读 Agent 与 MCP 设置中心脱敏示例截图。 |

以上只用于 GitHub 文档展示，不增加包内业务资源或改变当前 Release 输入。
