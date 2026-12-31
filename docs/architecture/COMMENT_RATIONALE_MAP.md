# InvoiceHub 注释与设计原因地图

[架构总图](../DEVELOPMENT_ARCHITECTURE.md#overview) · [任务导航](AGENT_TASK_MAP.md#quick-lookup) · [注释审查](#review)

- **业务保护**　[票头与同票](#invoice-guards) · [成本](#cost-guards) · [监控](#monitor-guards)
- **Agent 与 MCP**　[本机授权](#agent-guards) · [预制任务](#preset-guards) · [税务审批](#proposal-guards)

## 2026-12-30 打包二进制与字节码路径脱敏门禁（REL-PRIVACY-01）

- `src/invoice_hub/release/content_scan.py` 的 Rust `--remap-path-prefix` 构造器使用 `CARGO_ENCODED_RUSTFLAGS`（`\x1f` 分隔以兼容含空格与中文的本地路径，并清空旧 `RUSTFLAGS` 防覆盖），且因为 `rustc` 采用**最后一条匹配规则生效**，更宽泛的宿主主目录映射必须排在前面，更具体的工具链、仓库与 staging 映射排在后面；同时成对重映射原始与 `resolve()` 路径以覆盖 macOS `/tmp` → `/private/tmp`。
- 内嵌 Python 运行时清单哈希排除了字节码文件，不能仅靠清单对比替代缓存检查，因此在打包与验包阶段增加独立的 `__pycache__` / `.pyc` / `.pyo`（含嵌套 `.zip`/`.egg`/`.whl` 归档递归检查，超 4 层深度 fail-closed 直接拒放）零残留阻断门禁；由于 `python -I` 隔离模式会忽略环境变量 `PYTHONDONTWRITEBYTECODE=1`，所有阶段调用内嵌 Python 均须显式传 `-B`，Windows 运行时标准化 `runtime_manifest.normalize_windows_runtime()` 同步移除无业务用途的 `Lib/test`（含嵌套测试 `.egg` 字节码）。底层 `verify_tauri_windows_portable.verify_tauri_windows_portable()` 也在解压和执行 runtime probe 之前直接执行 `scan_release_binaries()`，确保绕开外层包装脚本的直调同样无法放行字节码或宿主路径；`content_scan.scan_release_binaries()` 仅在确认 `GITHUB_ACTIONS=true` 且该二进制通过兄弟 `site-packages/*.dist-info/RECORD` SHA-256 哈希核验时，对锁定第三方依赖放行公共 CI runner 默认主目录/工具链根（`runner`/`runneradmin`，避免 PyPI 官方在 GitHub Actions 编译的 `_pydantic_core*.pyd` 与我方 `windows-latest` runner 撞针），对非 CI 同名个人账户、未证明来源的 `.pyd`、自研宿主可执行文件、字节码、个人主目录、仓库根与 staging 标记保持 100% 零容忍。守护见 `tests/test_release_binary_privacy.py` 与 `tests/test_release.py`。

## 2026-12-30 全系统导览保护、多标签滚动隔离与 BK-02 / COST-10 / WS-23 边界

- `HomeView.vue` 与 `CompanyPanel.vue` 通过 `{ flush: "sync" }` 监听活动标签与公司子页签切换，在 Vue 切换 `v-show` 前同步保存原容器 `scrollTop`/`scrollLeft` 并在 `nextTick` 恢复目标标签独立滚动位置（新开标签及双击 `hi.` 刷新复位为 `0`，关闭标签清理缓存），避免共用 `.ws-content` 导致各标签页滚动同步串扰；守护见 `frontend/tests/guide-and-ux-wave.spec.ts`。
- `useGuideTour.ts::startTour()` 关闭 `VisualAtlas` 后必须等待 `await nextTick()` 再执行 `hasUnsafeGuideNavigationState()`，避免正在卸载的图谱弹窗误触发「检测到打开弹窗」降级；`FolderGuide.vue` 将「全系统图解 →」放在 `details.folder-guide` 外部 `.guide-inline-row` 中，确保 `details.folder-guide` 内仅在可用本地主目录存在打开按钮（守护 `company-setup.spec.ts` 权限断言）。
- `company_payroll_template.py` 在 `DRAFT_WRITE_LOCK` 内通过无覆盖硬链接创建 `做账草稿/申报数据.json`（不调用 `os.replace` 避免覆写外部并发创建的申报数据）；`storage/generations.py` 在 `/ledger-trace` 只读查询中传 `touch=False` 避免刷新目录 mtime；`CostLedgers.vue` 仅在 `snapshot.revision === ledger.source_revision && snapshot.pricing_date === date` 时展示 `inventory.opening` 期初依据。守护见 `tests/test_company_payroll_template.py`、`tests/test_company_views.py`、`tests/test_cost_workbench.py` 与 `frontend/tests/guide-and-ux-wave.spec.ts`。

## 2026-12-30 已有资料夹的匹配与复核

- `CompanyCreateForm.registrationDone` 根据确认前的检测结果统计已有目录。映射一经显式提交，清单会将来源记为 `user`，据此推断新建数量会误报。格式提示只说明缺口，不给出解析结论。另见 `FolderGuide` 的主目录定位与 `company-setup.spec.ts`。
- `relations.visibleSubdirs` 让只读绑定覆盖隐藏或不可用的本地路径。`format.ledgerSourceGap` 区分缺少汇总和已汇总零张。`CompanyLedger` 用成功查询解释日期未识别，空集合的校验不可证明资料齐全。见 `companies.spec.ts`、`wave4_native_skins_e2e.mjs` 和 `month_review_e2e.mjs`。
- `dossier.INTERNAL_DOSSIER_DIRS` 让标准和额外来源都避开可能与银行原件同名的处理结果。`company_detection.detect` 规范化输入路径再核对公司清单，避免同一路径的系统别名绕过已登记提示。见 `test_api_companies.py` 与 `wave4_native_skins_e2e.mjs`。
- `SourceCoverage` 的异步结果限本次公司和映射。换目录或重新检测后不得沿用旧选择，设置页填入需保护手工草稿与已占用目录。见 `company-setup.spec.ts`。
- `company_deduction.statistics_period` 同时服务月份展示和移动建议。只接受明确的单月证据，避免区间换行或跨页冲突把文件归到首月。见 `test_company_month_review.py` 与 `test_company_setup.py`。

## 2026-12-29/30 首页多布局工作台、日程/截止提醒、左栏浮层与银行回单保护边界

- 跨期截止和完成活动不能用发生日反推归档周期。两组提醒各自分页，仅在浏览器挪动已加载行会漏掉下一条。`home-tasks.spec.ts` 复核跨年周、切周期慢响应、截止重读和大清单收起。
- 选中公司决定查看对象，当前监控目录只代表活动档案。后台进程是否运行需单独核实。总览期间余额、整月证据与回单匹配各有独立口径。银行清单中的“提示”会被界面筛选隐藏，校验结论仍取完整报告。见 `typography-and-overview.spec.ts`、`wave4-native-modules.spec.ts` 与 `test_company_views.py`。
- 电税快照可逐种暂存，缺键无法推断零异常。`etax-readonly.spec.ts` 与 `etax_readonly_e2e.mjs` 守护清单状态、主体隔离、预览和确认边界。
- `api/routes/home_tasks.py` 统一挂载于 `/api/v1/workspace/tasks` 命名空间：`tests/test_workspace_frontend.py` 对已提交前端构建产物 `web/static/app/` 执行本机路径泄漏正则检查（拒绝含 Linux 用户主目录前缀的路由段），归入 `/api/v1/workspace/*` 既与全局搜索/项目索引一致又天然满足静态包脱敏契约。
- `services/home_tasks.py` 的 `_open()` 在显式 `BEGIN IMMEDIATE` 事务内逐条 `execute()` 执行建表、按 `PRAGMA table_info` 白名单增量 `ALTER TABLE ADD COLUMN` 与建局部表达式索引 `home_tasks_open_deadline`（严禁使用 `executescript()` 防止 Python 3.14 提前提交破坏迁移原子性）；序列化默认省略空新时间字段与 0 新增日历计数，保持 `API_CONTRACT_VERSION` 与旧单测 100% 向下兼容；删除/清理已完成通过 `?with_undo=1` 返回短期 `undo_token`（5 分钟 TTL、上限 64 份）并在 `POST /api/v1/workspace/tasks` 以 `{"restore_token"}` 单事务原样恢复原 `id`/`sort_order`/`completed_at`，同时继续禁止普通 `POST`/`PATCH` 客户端直写 `completed_at`。守护见 `tests/test_home_tasks.py`（32 项）。
- `HomeView.vue` 四款首页布局（`tasks-left` / `calendar-left` / `stacked` / `embedded`）共用同一组 `<HomeTaskBoard>` 与 `<TaxFilingCalendarCard>` 实例并通过 CSS Grid 排位，避免切布局卸载组件导致未保存编辑草稿丢失；可拖拽分割条经 `ResizeObserver` 按 `MIN_TASK_WIDTH=400`、`MIN_CAL_WIDTH=344`、`SPLITTER_WIDTH=12` 实时夹紧，窗口过窄（`< 756px`）自动单栏降级但不覆写 `localStorage["invoicehub.home.layout.v1"]` 中保存的宽屏比例。
- `stores/homeTasks.ts` 的 `addFromTaxDeadline()` 对 12366 官方征期标题折叠 `\r\n/\n/\t` 并截断限长、清理 `source_ref` 控制字符，防止多行官方标题触发后端单行校验 422；`ensureMonthSummary()` 使用按月份请求代次防竞态并在写操作后刷新邻月缓存，确保跨月嵌入式周历标记不陈旧；`TaxFilingCalendarCard.vue` 挂载时复用并发 `store.status` 防止切页返回时闪现虚假联网错误；`tooltip.ts` 将桌面左栏 `.rail` 内提示统一锚定右侧弹出，`.ws-head-button` 锁死 `flex: none; 32×32px` 避免红点挤压遮挡铃铛。守护见 `frontend/tests/{home-tasks,toast-snackbar-tooltip}.spec.ts`。
- `check_continuity` 将 `OPENING_MISMATCH` 关联到后一张对账单。即使本月收支等式成立，期初仍可能与上期期末不符。按账户和起始月记录异常，避免仅标记账户导致范围合计误报可信，或整张标错牵连跨月单的其他月份。由 `tests/test_company_bank_transactions.py` 守护。
- `services/company_bank_transactions.py` 与 `BankWorkspace.vue` / `MonthReviewBankDetail.vue` 对回单视图与流水视图执行双向 `match_status` 422 校验（`view=receipts` 拒 `ambiguous`、`view!=receipts` 拒 `standalone|undated`），遇到 `409 BANK_SNAPSHOT_STALE` 全入口清空旧载荷并锁死交互直至重读成功，且重读时清空失效 `account_ref` 并在 `422 BANK_ACCOUNT_NOT_FOUND` 时归零重试防止恢复死锁。守护见 `tests/test_company_bank_transactions.py` 与 `frontend/tests/bank-workspace.spec.ts`。

## 2026-12-29 工作区体验重构保护边界（M0a / M1 / M2 / M3）

- `DirectoryInvoices.vue` 的 `td.status-cell` 保持原生 `table-cell` 布局、仅在内层 `.status-cell__content` 使用 `inline-flex` 渲染唯一可点击状态胶囊：防止 `<td>` 直接设 `inline-flex` 破坏表格底线对齐；保留 `localReviewable` 与 `sourceActions` 权限分离（非监控本地目录允许 10 字段核对，不放开删除/打印/改名）。`DirectoryPanel.vue` 将多根节点 `<DirectoryInvoices>` 包在 `<div>` 中再应用 `v-show`，避免 Vue 3 运行时对 fragment 根忽略 `v-show` 导致切「文件管理与导入」后丢失筛选状态。
- `CompanyBusinessHost.vue` 为每个公司维护唯一业务实例（消除 `CompanyPanel` 与 `WorkspaceModule` 历史双挂载），且 `monthly` 账簿 watcher 必须带 `{ immediate: true }`，避免首次从公司总览直达 `/review/monthly` 时因 `opened` 已在首轮同步写入而漏发 `/ledger`。
- `CompanyVouchers.vue` 将 `props.active` 失活监听与 `selectedFile`/`month`/`companySourceKey` 切换监听拆离：离开凭证页去 `/review/monthly` 查看资料时仅关闭瞬态弹窗，绝不清空 `selectedVoucher`、`editing`、筛选条件与未保存 `edits`，确保返回 `/bookkeeping` 后未保存草稿零丢失。守护见 `frontend/tests/month-review-navigation.spec.ts` 与 `business-host-singleton.spec.ts`。
- `services/company_bank_layouts.py` 的 `layout_revision_for_root` / `discover_for_root` 绑定调用方传入的精确银行目录路径，避免公司同时存在标准与自定义嵌套银行目录时读错版式配置；`WorkspaceSidebar.vue` 挂载文档级 `Escape` 监听关闭通知中心/顶部菜单/公司切换器，防止点击禁用态按钮焦点落回 `body` 后无法用 `Escape` 退出遮挡侧栏的弹窗。守护见 `tests/test_company_bank_{transactions,previews}.py` 与 `scripts/dev/wave0_ux_e2e.mjs`。

## 2026-12-29 赞赏入口（WS-18）

`ensure_first_opened_at` 并发插入后以读回值为准，避免多个启动进程各用不同时间。`services/diagnostics.py` 导出时丢弃陪伴和赞赏字段及相关访问日志行，因为图片路径可能暴露所选金额。`SponsorModal.vue` 和官网在切换金额时更换图片节点，避免加载期间沿用旧码。由 `test_ws14_about_and_redaction.py`、`test_website.py`、`sponsor-modal.spec.ts` 和官网交互回归守护。

## 2026-12-29 监控子进程回收、优雅关机上限与临时识别 Windows 共享冲突重试

- `services/monitor_bridge.py` 的 `_SPAWNED_PROCESSES` 与 `_reap_spawned_process()`：`MonitorControlService.monitor_bridge()` 每次 HTTP 请求均构造新的 `MonitorBridge` 实例，旧实现在 `start()` 后丢弃 `Popen` 句柄，导致 POSIX（macOS/Linux）上监控守护进程响应 `.invoice_stop` 优雅退出后沦为僵尸进程（`Z`），而 `is_pid_alive()` 仅靠 `os.kill(pid, 0)` 无法区分僵尸，造成 `stop()` 硬等满 20 秒并误报 `forced=True`。模块级句柄表在 `status()`/`stop()` 探测前调用 `proc.poll()` 即时回收并保持 `returncode` 与 mock 兼容；守护见 `tests/test_monitoring.py::test_monitor_bridge_stop_reaps_child_without_forced_timeout`。
- `api/main.py::uvicorn.run(..., timeout_graceful_shutdown=5)`：限制 `SIGTERM` 后等待桌面 WebView 长连接或 SSE 断开的上限，防止 `/api/v1/server/shutdown` 写出 `stopped` 后 `127.0.0.1:8766` 长期不释放；守护见 `tests/test_api_contract.py`。
- `services/temporary_recognition.py` 的 `_read()` 与 `_write()`：参照 `services/document_index.py::_write_cache_json`，对 Windows 跨进程轮询与子进程 `os.replace` 并发触发的瞬态 `PermissionError`（`winerror in {5, 32, 33}`）执行有界重试（最多 20 次 × 50ms），避免正常识别轮询被误报为 404「识别记录不存在或已损坏」，且对非 Windows 或持续权限拒绝立即/有界失败不隐藏错误；守护见 `tests/test_temporary_recognition.py::test_session_read_and_write_retry_windows_sharing_without_hiding_permanent_errors`。

## 2026-12-22/23 TAX-06 只读 Prompts、税务参数绑定、公开附件/日历脱敏豁免与三代官方 Skill 兼容

- `mcp/prompts.py` 与 `mcp/tools.py` 的地区码和年月正则统一使用 ASCII `[0-9]`（禁用默认 Unicode `\d`），防止全角数字（如 `３２００００`）绕过格式校验；`prompts/get` 仅以 JSON 参数块加显式数据边界声明生成 `role: "user"` 文本，且绝不调用 `GatewayClient` 或触碰私有文件，确保不绕过后续 `tools/call` 授权。
- `mcp/tools.py::TaxArguments` 与 `agent_gateway.py::_call` 仅允许 9 项 `tax_kb`/`tax` 工具省略 `target_id` 并由已认证网关绑定配对记录中的 `agent["target_id"]`（因 `AUTO-03B-8` 隐藏界面原始 `target_id` 后，新会话触发 MCP Prompts 或「试试这样用」无法获知目标哈希）；显式传错 `target_id` 或活动目录切换仍严格返回 `SCOPE_DENIED`，15 项基础工具与 `wait_for_events` 保持 `target_id` 必填。`search_tax_kb` 在 Schema、Prompts、`SKILL.md` 与 `taxKbPrompts.ts` 同步显式注明 `category`（`180`–`184`）须搭配 `source_id="chinatax_znhd"`，避免模型试错触发 `TAX_KB_FILTER_INVALID`。
- `agent_redaction.py::AgentRedactor.filter` 的 `collect()` 与 `walk()` 仅对 `invoicehub.get_tax_calendar` 的 `items[].authority_name`（公开税务机关名）及 `invoicehub.get_tax_policy_full` 的 `document.attachments[].name` / `size_bytes`（已由 `cached_attachments` 严格白名单校验的官网附件元数据）定向豁免敏感词登记与字段放行，防止带官方附件的法规公告（如《国家税务总局公告 2024 年第 11 号》）误触 `REDACTION_BLOCKED`，同时绝不放松 `insight`、顶层 `document.name`、`summary_only`、`denied_fields` 及其他工具的脱敏拦截。
- `agent_adapters.py` 保留 `_LEGACY_SKILL`（v1 无 `skill_hash` 清单兼容）、`_PRESET_SKILL`（v2 预制任务）与当前 `SKILL`（v3 双路检索与办税日历）三代官方哈希集合 `OFFICIAL_SKILL_HASHES`：未改动旧版可平滑 `refresh`/`remove`，任何用户本地改动仍按 `409 ADAPTER_ENTRY_CONFLICT` 拒写。
- `TaxAgentPromptExamples.vue` 结构上不接收公司名/税号/金额 props，且在 `TaxKnowledgeBase.vue` 顶部默认折叠，保证零公司 PII 拼接且不挤占 390×844 首屏检索与首条结果。守护见 `test_mcp_stdio.py`、`test_agent_policy.py`、`test_agent_gateway.py`、`test_agent_adapters.py`、`frontend/tests/{tax-kb,n1-automation-agent-ui}.spec.ts` 与两套 Chrome E2E。
- `scripts/tools/invoicehub.py::_restore_sibling_venv_site_packages` 仅在 `sys.prefix == sys.base_prefix`（宿主如 WorkBuddy 5.13.1 `resolveHarnessMcpServers` 对 `.venv/bin/python` 执行 `fs.realpath()` 解引用跳过 `pyvenv.cfg`）时校验并附加同核非符号链接 `.venv` 中与当前 Python 主次版本一致的 `site-packages`（再保持 `src/` 位于 `sys.path[0]`）；已激活虚拟环境与不含 `.venv` 的打包发行版均为无操作，拒绝符号链接 `.venv` 防越界注入。守护见 `test_mcp_stdio.py::test_launcher_survives_realpath_dereferenced_venv_python` 与 `test_launcher_ignores_symlinked_sibling_venv`。
- `TaxKbReader.vue`、`TaxKbNoteEditorModal.vue`、`TaxKnowledgeBase.vue::refreshApprovedNotes` 与 `prototype.css`（`.tax-kb-insight` / `.tax-kb-isolation-header` / `.tax-kb-card` / `.tax-kb-md` 显式 `grid-template-columns: minmax(0,1fr)` 及 `.tax-kb-ai-toggle` 换行约束）：消除 1200×800 / 1440×900 嵌入式阅读器右侧卡片撑破与文本裁切，并在批准 MCP 笔记/导读提案触发 `workspace:tax-kb-updated` 时同步刷新当前打开阅读器的关联笔记与导读卡；`SettingsAgentPanel.vue` 正式版移除权限模拟器并将 `redacted` 置为配对与下拉首选项。守护见 `frontend/tests/{n1-automation-agent-ui,tax-kb}.spec.ts` 与 `scripts/dev/{n1_automation_agent_e2e,wave0_sources_taxkb_e2e}.mjs`。

## 2026-12-22 完整票号与供应商明细核对

完整票号保留前导零。税额行和价税合计行均可能用于发票读回，所以按用户选择追加到各行。辅助证据不能借导出户名消除同额歧义。守护见 workspace-p3.spec.ts 和 test_voucher_import_check.py。

## 2026-12-22 捷锐导出与序时账隔离核对

导出号可能因跳过未审核或已导出的凭证而变化，须回查所选文件的导出记录。只比较张数和借贷总额会漏掉科目错位、供应商变更和分差转移。标准九列序时账还缺少供应商，不能用摘要或原导出补作独立证据。`test_voucher_import_check.py` 同时守护换号、分录重复、同额误配、预检与读回分离、缺完整票号时重新生成暂停。

## 2026-12-22 月末结账前核查

空月份也会缺银行对账单，不能靠遍历凭证收集全部异常。多份审核表可能重复包含同一业务，选一份计数并单独提醒其他表尚未办结的更正。见 `test_month_close_month_and_table_isolation` 和 `test_month_close_does_not_hide_correction_in_other_current_book`。核查期间换表会让旧凭证号指向另一笔业务，整体读取变化须拒绝，单项反查仍需比对修订。见 `test_month_close_rejects_concurrent_workbook_change`、`month-review.spec.ts` 和 `workspace-p3.spec.ts`。

## 2026-12-22 人工科目建议与分歧复核

生成分录也会通过审核。若把所有通过行写入旧习惯文件，导出会反过来改变下一次重建的依据。绑定来源的工作区只随正式导出保留人工改科目的证据，见 `test_manual_account_advice_only_after_export` 和 `test_default_and_summary_only_do_not_teach`。已导出的原表仍可登记更正，读取建议要复查原表。缺失样本可能隐藏分歧，见 `test_account_advice_previous_month_respects_correction` 与 `test_partial_history_never_turns_a_conflict_into_a_suggestion`。

## 2026-12-22 多账户、多税种与跨期冲销凭证

不同银行的流水编号、日期、金额和余额均可能相同。去重和序时账配对都必须区分本方账户。新增账户后用旧手续费快照中的贷方编码识别原户，防止重导。见 `test_two_accounts_same_flow_fees_and_readback` 和 `test_previously_exported_fee_not_reissued_for_new_account`。仅勾选不能证明原购入挂在待认证，见 `test_prior_pending_input_readback_once`。仅批准红票不能证明蓝票已处理，见 `test_credit_partial_and_excess`。

## 2026-12-21 凭证审核体验与生成准确性

分批审核会改变同签名凭证的排列。若以本批序号认定已有导出，后审批的一张可能永远被跳过。`test_same_entries_different_origins_in_reverse_batches` 核对两份独立历史和重试。跨月表仍可阅读，但缺资料不能借用另一月对账单。由 `test_missing_bank_is_scoped_to_month_in_review_and_export` 覆盖外部填入通过和分月拦截。分栏先记下筛选顺序再保存，防止移除当前项后跳过下一张，由 `workspace-p3.spec.ts` 守护。

## 2026-12-21 凭证备份空间与历史核查

`company_voucher_archive.Entry.scan/view` 分开扫描清单和核实本页内容，避免大量历史反复读取所有配套文件。只有合格的同公司清单才能提供期间。`inventory` 单独补查当前关联，防止达到扫描上限后把中断备份误报成丢失。`test_archive_many_batches_check_only_page_and_preserve_active` 与 `test_archive_read_rejects_marker_change` 守护页内读取量、截断与关联变化。前端的名称、自然序号和时间仅用于辨认，配对、预览、查询与确认始终绑定服务端原标识。

## 2026-12-21 配套文件备份与人工确认恢复

配套文件由公司各期共用，不能按页面选中的月份或最近历史猜测恢复方向。`Publication.begin` 先存两侧原件，`Recovery` 以当前表锁定目标，`_guard` 在临时文件落盘后重验，失败保留核对依据。`VoucherRecovery` 只查询未决批次，不继承上次勾选。`test_recovery_interrupted_again`、`test_recovery_late_edit_during_flush` 和工作区前端测试守护再次中断、另存和丢回执。

## 2026-12-21 凭证发布中断与重连核查

先更新参数再替换审核表时，网络中断可能留下旧表和新参数，单靠工作簿可读或进程内锁无法证明版本一致。`Publication` 在更新前独占创建摘要记录，结果不明时保留核对依据。撤回仅限当前仍匹配候选的配套文件，防止覆盖第三方修改。守护见 `test_reconnect_checks_whole_publication`、`test_generation_parameters_interrupted_and_invalid_marker`、`test_interrupted_first_generation_never_looks_empty`、`test_marker_flush_failure_keeps_original` 和 `test_windows_open_handle_prevents_draft_replacement`。

## 2026-12-21 凭证连续翻页与写入中断核对

`company_vouchers._published` 处理替换后回执丢失，若文件已经等于新表，盲目回滚将导致旧记入期配上新分录。分不清时停止重放，页面不得用另一张可读审核表解除锁定。`draft_history` 的复用以原件完整摘要为准，防止时间戳和长度相同的替换穿透。守护见 `test_verified_timeline_reuse_and_invalidation`、`test_changed_while_serving_cached_page_is_conflict`、`test_save_failure_does_not_replay_or_misreport`、`test_rebook_lost_ack_keeps_new_metadata_and_does_not_replay` 与 `workspace-p3.spec.ts`。

## 2026-12-21 大型凭证工作簿稳定性

长表的写入时间会扩大与外部编辑重叠的窗口。`company_vouchers._require_revision` 在候选写完后核对原表，重生成失败要恢复关联参数。`company_voucher_versions.backup` 分块复制后核验目标摘要。`review_record.read` 不能跳过空段，长备注丢失中段仍可能是合法 JSON。`jierui.read_review_xlsx` 关闭只读工作簿后释放共享字符串引用，避免两次打开之间重复保留大块历史。守护见 `tests/test_voucher_pipeline.py` 的 `late_external_edit`、`incomplete_streamed_backup`、`unselected_history_damage`、`long_records` 与 `check_sheet_ignores_external_dimensions`。

## 2026-12-21 复核记录分页与损坏审核表核查

按需展示不能跳过未选凭证的复核记录校验，也不能把摘要当成完整历史保存。读前和读后核对版本，避免翻页时混入另一次修改。当前表不可用时只能按同名归档查看当时的值，不足以确认当前制单依据。`tests/test_voucher_pipeline.py` 覆盖多凭证内存、过期行范围、损坏的非选中记录、读取期间变更及受限备份选择。`frontend/tests/workspace-p3.spec.ts` 守护冲突重读失败时的人工输入与锁定。

## 2026-12-21 跨表差异与单张凭证恢复

同一业务的凭证号可能跨表改变。异常列表只作提示，恢复时重新按公司目录、双版本和来源取数。备份独占创建并校验字节，目录链接、损坏候选和版本冲突不得导致原表被替换。见 `tests/test_voucher_pipeline.py`。`frontend/tests/workspace-p3.spec.ts` 覆盖迟到响应和显式确认，防止用户切换历史页后错选。

## 2026-12-20 凭证异常处理、复核历史与导出更正

服务端执行恢复前必须检查是否已导出，此时分录尚未替换，单看变更前后的差异会漏拦。改期影响公司其他月份，按与制单相同的票据身份检查。来源变化时仍可关联原疑问，但不得沿用旧数量或通过结论。首行删除时复核记录随凭证移动，避免错挂。守护用例见 `tests/test_voucher_pipeline.py` 的导出更正、恢复、重生成、人工标记与记录损坏场景。

## 2026-12-20 自动化凭证与当期来源核对

工作区跨月读回按完整票号缩小匹配，历史库存缺连续基线不得按本月价格倒推。人工摘要与表格行号不决定来源。审核依据变化须重审，同一业务已导出时改走更正。凭证来源弹窗只读，迟到响应不得覆盖当前审核。守护测试见 test_voucher_pipeline.py 与 voucher_pipeline_e2e.mjs。

## 2026-12-19 网银文字 PDF 与回单字段核对

- `pdf_layout.extract` 为可识别的银行抬头与纸张尺寸生成摘要，防止相同表头的不同银行复用固定账号。无抬头或同银行多账户仍需核对原件账号，不能把纸张尺寸当作开户证明。
- `layouts._controls/evaluate` 用独立控制数发现首笔漏行，禁止通过取消已知映射绕开冲突。`checks.check_statement` 将整表合计与实际交易页分开，避免多页明细仅核第一页。见 `test_bank_pdf`。
- `matching.match_receipts` 在同一候选集检查双向唯一性，不能让行顺序决定同额回单归属。回单金额不加到流水上。`BankLayoutService.preview/save` 区分只读试算与用户计划，避免缓存成为写入凭据。见 `test_bank_pdf`、`test_bank_preview_requires_ui_file_and_cannot_save`。

## 2026-12-19 月度核对、收付款分摊与凭证追溯

- 流水文件排序与列映射都能改变行号。`company_settlement._reserve_manual` 使用两端证据键，`company_views.compare` 在回单关联前比对解析后的对账单。人工部分占用的两端都退出自动匹配，避免重复使用。`test_company_month_review` 用跨期、换源与金额上限守护。
- `company_month_review.attach_vouchers` 同时检查原始来源与银行对账，`trace_evidence` 只追踪既有 ID。草稿中保存的超链接、同额或邻近日期不能独立证明关联。
- `MonthReview` 在结果不明时关闭旧编辑器并重查。`SalePlanLookup` 区分计划登记票号和同日同购方候选。`OverviewDocuments` 对同一回单保留有发票证据的方向，避免应付结果先到时丢失销项关联。`month-review.spec.ts` 守护回单去重、未知响应单次发送及只读查询。

## 2026-12-18 月度资料核对与开票衔接

导入阶段只接受最新文件集与冲突策略的预览。来源检查在扫描前后复核身份，候选数据不能授权登记。切计划不能把销项候选当作读回值，未决写入不触发额外查询。票面文字层读取失败不重复创建预览。守护测试见 test_company_setup、test_file_preview、test_invoicing_workflow、invoicing-drafts.spec.ts 和 month_review_e2e。

## 2026-12-18 税务授权和公开正文

`agent_gateway.py` 将访问放行时的规则判定绑定到单次提案，保存前复核策略版本、有效判定、会话与目录。仅检查永久 allow 会误拒 once/session。公开法规、笔记和导读可有同名字段，`AgentRedactor.filter` 依工具和返回分组识别公开原文，字段禁用仍先执行。守护见 `test_agent_gateway.py`、`test_agent_policy.py` 及 `n1_automation_agent_e2e.mjs`。

## 2026-12-16 客户端跨版本运行

客户端可能长时间持有旧 stdio 进程。`GatewayClient.live_tools` 通过独立短会话获取新工具定义，避免发现过程占用长期调用会话。网关重启会使旧连接失效，调用前可重连，调用后不可重放。配置文件存在仍可能缺少服务条目，`AgentAdapters._binding` 单独判断。跨路径更新必须先验证托管所有权。见 `test_running_stdio_follows_restarted_gateway_without_replaying`、`test_managed_refresh_is_atomic_and_preserves_other_clients`、`test_core_tracks_and_ships_mcp_with_the_application`。

<a id="preset-guards"></a>

## 2026-12-15 预制任务的身份和结果

`GatewayClient._exchange` 只在建立本机通道时区分权限拒绝。客户端发现工具不需要连接网关，不能由此推断服务状态。凭据读取失败仍按未配对处理。守护测试为 `test_channel_failure_is_precise_and_private_for_mcp_and_cli`。预览环境可能静默忽略外部链接。`AgentPresetTasks.vue` 在点击时启动复制，独立请求本机服务打开客户端。系统超时后窗口仍可能出现，`PresetReceipts.launch` 在锁内占用一次打开机会，锁外调用系统。回执可在系统返回前完成，迟到的打开结果不能覆盖它。守护测试见 `test_launch_reservation_releases_lock_before_os_dispatch` 和 `n1-automation-agent-ui.spec.ts`。

客户端可能把重复文件数复述成计价票数。`mcp/protocol.py` 仅在发票预制汇总成功后用 `invoice_summary_text` 格式化网关已过滤的摘要，避免重新读取投影泄露禁用字段。JSON 保留在首块以兼容机器读取。守护测试为 `test_invoice_text_uses_only_filtered_gateway_fields`。

`preset_arguments` 只从配对取目标，单行分页不能裁掉全量统计。`PresetReceipts.begin/finish` 阻断串单、重放及客户端伪造结果。链接打开和模型回复都不能证明网关执行成功。`AgentPresetTasks.vue` 用请求代次隔离切换前后的回执。适配器按安装时的 Skill 哈希判断是否可以清除，旧清单仅匹配旧原文。守护测试见 `test_agent_presets.py`、`n1-automation-agent-ui.spec.ts` 与 N1 浏览器场景。

## 2026-12-14 电税防误写

`etax_readonly.py` 在建锁目录前先验主体，锁内重读公司。WS-07 小计跳过未知值，比较前必须检查清单证据。TAX-01 只读模式绕开建库和迁移。`guard()` 分层：凭据与红区完整模块名全局递归硬拒，短动作词拦截键名、控制字段与独立动词值，仅对顶层 `snapshots` 下精确只读证据路径（含合法 `TAX_TYPES`）放行正常业务描述，防止控制字段嵌套同名后缀绕过。税费与申报分属两个文件，写税费前把原字节原子备份为普通文件，第二步失败用备份回滚；进程中断保留标志并阻止重放，不能承诺跨文件断电原子性。仅社保回写不改税费记录与 revision。守护见 `test_etax_readonly.py`。

前端 `api/etaxReadonly.ts` 与 `etax/useEtax.ts` 保持同等只读恢复与防误写边界：离线 JSON 粘贴在 `JSON.parse` 前独立扫描重复键并拒绝裸 JS 数字（不强转十进制文本），错误映射只读 `error.code` 绝不回显载荷；公司切换按 `companySourceKey` 重建组件且经会话级 `WeakMap` 等待在途写入，超时/5xx/409 冲突锁定全部写入并只读 `GET /state` 核对 `applied_previews`，经人工确认才解锁；`ETAX_RECOVERY_REQUIRED` 硬锁至人工核对残留文件。`EtaxDesk.vue` 对步骤标签、红/琥珀警戒卡与禁用态主按钮使用显式选择器与语义令牌，防止在合并后的 `app.css` 中被后序 `prototype.css` 规则覆写或因 `opacity` 叠乘变虚。守护见 `frontend/tests/etax-readonly.spec.ts` 与 `scripts/dev/etax_readonly_e2e.mjs`。

## 2026-12-14 成本工作台的版本与草稿

- `CostLedgers` 快速切入经营工具时仍需取得公司来源类型。首读完成前隐藏写入口，防止误放行服务器来源。选行按公司持有，关闭弹窗时拒收失效的预检。
- `CostEdit` 编辑预填必须回读同版本完整表，避免分页条件下整表替换丢行。`CostRules` 整表草稿版本变化须重新核对，避免覆盖行内规则。
- `CostCart` 价格信号不授权导出或占位。超时可能发生在原子替换之后，必须按包查证，禁止重发。守护测试见 `cost-workbench.spec.ts` 与 `cost_v2_e2e.mjs`。

## 2026-12-13 成本台账与多票清单

- `cost_ledgers._references` 只对本公司活动目录签发可重新解析的原票标识，防止位置跨目录复用。`invoicing_suggestions.suggestions` 对外公司仅返回编码四字段，禁止把档案或检索别名带入推荐。
- `cost_batches._groups/_commit` 绑定折扣和商品，整批复算后复用 COST-08 锁内原子替换。`cost_pending.batch_views` 按购方与实销量双重封顶，避免补录、其他客户或红冲误核销。守护见 `tests/test_cost_workbench.py`、`tests/test_source_bindings.py`。

## 2026-12-09 自动化下拉导航与 Agent/MCP 管理前端护栏（N1-1 / N1-2）

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `frontend/src/App.vue::autoAnchorRef` / `openAutoMenu` / `toggleAutoMenu` | `v-for` 内的字符串 `ref` 在 Vue 3 会收集为数组而非单个元素，且鼠标移到展开按钮时 `@mouseenter` 先打开菜单会导致随后的 `@click` 将其立刻关闭；因此必须使用函数 `ref` 并区分「悬停预览」与「点击固定（`autoMenuPinned`）」，同时将下拉菜单 `Teleport` 至 `body` 防 `.rail` 纵向滚动裁切。 | `frontend/tests/n1-automation-agent-ui.spec.ts`、`scripts/dev/n1_automation_agent_e2e.mjs` |
| `frontend/src/stores/agents.ts::resolveApproval`、`AgentApprovalModal.vue`、`TaxProposalApprovals.vue` | 两处必须共享请求锁，避免换入口重复提交。`frontend/tests/tax-proposal-approvals.spec.ts` 覆盖异常回执与其他提案可用性。外部 Agent 授权或税务提案审批若在网络超时/5xx 时自动重发 POST，可能造成重复写入或重复授权；因此未知失败必须锁定该 `request_id` 按钮并仅发起只读 `GET /api/v1/agents/approvals/{id}` 核验真实状态，同时所有外部 Agent 提案均以纯文本渲染（零 `v-html`）。 | `frontend/tests/n1-automation-agent-ui.spec.ts`、`scripts/dev/n1_automation_agent_e2e.mjs` |
| `frontend/src/components/SettingsAgentPanel.vue`、`settingsRegistry.ts` | 设置中心扩展至 15 项后切入声明式注册表与侧栏关键词筛选；`#agent` 严格保持零 `<code>`、零裸露 `<dl.settings-kv>` / `<pre>`，差异预演放 `WsModal` 纯文本区域、原始令牌绝不展示。 | `frontend/tests/{settings,n1-automation-agent-ui}.spec.ts` |

## 2026-12-07 监控无锁入队、应用内红点替代 Windows NotifyIcon 与回收站防覆盖还原

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `monitoring/state.py::MonitorState.notify_invoice_change` | Windows PowerShell 创建 `NotifyIcon` 会在退出后把大量托盘图标遗留在任务栏隐藏区；改为写入 SQLite `notifications` 并经 SSE 与 Tauri Host 合成单个应用图标红点（`0` 隐藏、`1–99` 数字、`>99` 显示 `99+`），彻底消除多图标残留。 | `test_monitoring.py` 通知单元测试、`test_notifications_and_badge.py`、Rust `cargo test` |
| `monitoring/daemon.py::Handler.on_any_event`、`_wait_for_stable_paths`、`services/monitor_bridge.py::_base_env` | 原回调线程若争用同步写锁会丢失或延误高并发保存事件；改为无锁入队 + 文件写稳窗口 + `(2.0, 4.0, 8.0)` 重试，并在 `_base_env()` 兜底包源码 root 路径进 `PYTHONPATH`，防止测试或外置根目录子进程 `ModuleNotFoundError`。 | `test_monitoring.py` 全量守护测试 |
| `platform/trash.py::restore_from_trash` 与 4 条 `/restore` 路由 | 删除撤销是高频容错动作，必须严禁覆盖用户删后新建的同名文件或穿越符号链接，且不得将回收站真实物理路径直接暴露给前端传入；故采用不透明 `job_id`/`trash_id` 凭据加目标存在性/链接双检查。 | `test_trash_restore.py` |
| `src-tauri/src/app_icon.rs::AppIconState` | Python 收到宿主成功响应后才写盘。角标只取主线程锁内的已提交选择，失败重放上一帧，避免旧文件或迟到命令覆盖新图标。Windows 窗口借用句柄，须等所有窗口替换后再回收。 | `test_tauri_lifecycle_contract.py`、`cargo test` |
| `frontend/src/scrollLock.ts`、`InvoicePreviewZoomStage.vue` | 预览抽屉与 `WsModal` 均需锁定 `html.ws-modal-open`；引用计数锁确保多层叠加关闭时不提前恢复背景滚动；缩放舞台以容器视口中心计算对称滚动补偿，使发票在滚轮与按钮缩放中保持居中均衡。 | `preview-zoom-backdrop.spec.ts`、`tests/app.spec.ts` |

<a id="proposal-guards"></a>

## 2026-12-09 税务 MCP 提案审批与法规快照复核（BE-P4-04）

| 位置 | 原因与约束 | 守护测试 |
|---|---|---|
| `AgentGateway._expire_tax_proposal_locked/_create_tax_proposal/resolve` | 税务提案没有等待中的 MCP 调用线程负责超时收尾；审批列表读取与新提案入队都需清除过期项并写入终态，否则 UI 可继续显示待处理且 16 项上限会被永久占满。批准只引用服务端闭包绑定的预览，不接受客户端重放正文，并重核 policy revision 与当前 TargetProfile；写入前先持久化 `proposal_approving`，让 UI 的未知回执可查询且避免重放，重启时核对目标存储的同 ID 收据：已写入则恢复 saved，无收据才转为中断；禁止在结果未知时盲目重放。 | `test_tax_proposal_timeout_is_persisted_and_removed_from_pending`、`test_tax_proposal_receipt_recovers_after_commit_exception_and_is_not_replayed`、`test_tax_proposal_restart_recovers_only_with_destination_receipt`、TAX MCP 收据测试 |
| `TaxKnowledgeNotes._commit_locked`、`propose_tax_insight` 提交闭包 | 提案与批准之间法规可能被修订、废止或切换效力；仅比较原文 hash 不足以识别关系图变化，因此批准时复核 `effective_status` 与 revision/repeal alert，并在笔记写入边界再次扫描 PII/CAS。失败时不得写盘。税务页使用受限纯文本预览而非执行 Agent Markdown；审批网络结果未知时只查同一任务，不自动重发。 | `tests/test_tax_mcp_tools.py` |

## 2026-12-16 月历、官方来源与查询顺序

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `tax_kb_http.py`、`tax_kb_providers.py::_execute_https_request` | 同站换栏复用建连开销。代理隧道绑定目标，不能跨站借用。连接异常不重发，每次仍先校验地址。 | `test_connections_recheck_host_and_isolate_proxy_and_idle_tunnels`、`test_incomplete_or_failed_response_closes_without_replaying` |
| `taxKb.ts`、`TaxKnowledgeBase.vue`、`taxKbMarkdown.ts` | 查询菜单与文档地区、历史默认值分开。删除按钮消失前恢复输入焦点，否则 Esc 失效。全文不依赖配对实例的缓存。 | `tax-kb.spec.ts`、`settings.spec.ts`、`wave0_sources_taxkb_e2e.mjs` |
| `tax_kb_catalog.py::guide_matches` / `tax_kb.py::catalog` | 指南列表的 MLBH 可能为空，只能核对目录名路径或已观察到的注销别名。地区树不能代替业务、场景主题。禁用客户端随意提交编号。 | `test_regional_catalog_browse_page_identity_and_observations`、`test_guide_directory_matches_real_path_shape_and_follows_only_an_explicit_official_reference` |
| `tax_kb.py::_fetch/_reference`、`tax_kb_catalog.py::attachments` | 链接不授权自动抓取。引文须从官网父文档复核，附件仅供点击，附件清单不可用不阻断原文。 | `test_forms_require_matching_title_and_real_table_and_keep_only_verified_files`、`test_znhd_material_links_dates_and_same_site_citations` |
| `tax_kb_cache.py::_db/search` | v3 扩展列与版本一起迁移，AUTO-04 旁路必须保持原库字节和边车文件不变。 | `test_cache_v2_readonly_is_byte_stable_then_v3_accounts_for_extras`、`test_cache_migration_rolls_back_new_columns_and_retries_cleanly` |
| `tax_kb_cache.py::store_search` / `stores/taxKb.ts::openDocument` | 列表快照寿命短于正文。发现官网效力、标题或日期变更时持久标记原文过期，防止快照淘汰后旧正文重新被判为新鲜，离线重读旧正文不能覆盖新日期。 | `test_znhd_material_links_dates_and_same_site_citations`、`frontend/tests/tax-kb.spec.ts` |
| `tax_kb_providers.py::_page_total` / `tax_kb.py::search` | 官网原始总数决定翻页，页内不可读项不能提前截断后页。页码、页长与来源独立缓存，错页不缓存。 | `test_official_pages_reuse_only_same_source_page_and_size`、`test_inconsistent_official_page_is_retryable_and_skipped_rows_preserve_next_page` |
| `tax_kb.py::_official_link/_fetch` | 保留已有文档、钉选和笔记键，浏览器单独转到详情。开头注释可引用其他公告，优先使用同篇同网址快照中的官方文号。 | `test_znhd_online_search_detail_relations_and_12366_calendar` |
| `tax_kb_providers.py::_search_12366/_fetch_12366_law` | 官方页面按 `ZLFLAG` 选择 `ZLBFRQ` 或 `ZLFBRQ` 作为显示日期，只把已知 `ZLSFYX` 值映射为效力状态。详情仍核对编号和类型并拒绝空正文，避免错把引用字段、未知枚举或错误页写入缓存。 | `test_12366_specialized_sources_read_public_results_and_fail_closed`、`test_12366_detail_checks_public_record_identity_and_rejects_empty_body`、`test_12366_effective_status_maps_only_known_codes` |
| `TaxKbReader.vue::failedResult` / `tax_kb.py::document` | 空正文和错编号也可能来自可用的站点。提示核对原文，只有同一文档 ID 的官网链接能用于失败页，防止用户打开上一条资料。 | `test_12366_answer_omits_cited_number_and_failed_read_retries_same_article`、`tax-kb.spec.ts`、`wave0_sources_taxkb_e2e.mjs` |
| `TaxKnowledgeBase.vue::changePage/backToList` | 翻页和原页重试沿用已提交词。返回聚焦原条目，保留草稿和当前位置。 | `tax-kb.spec.ts`、`wave0_sources_taxkb_e2e.mjs` |
| `TaxKnowledgeBase.vue::setSearchScope` / `taxKb.ts::search` | 草稿只由检索或常用词提交。本地转联网清空已提交词，防止自动发送本地输入。发请求时清旧结果，避免错误下误点上一批。 | `tax-kb.spec.ts`、`wave0_sources_taxkb_e2e.mjs` |
| `TaxFilingCalendarCard.vue::isOffline` | 用户选择本地才限制联网，来源不可达仍须可刷新。 | `tax-kb.spec.ts` |
| `TaxFilingCalendarCard.vue::calendar` / `onDateLeave` | 按真实截止日标记；离开日期后留短暂过渡让浮层保持可读。切换月份或数据范围时关闭旧事项。 | `frontend/tests/tax-kb.spec.ts`、`wave0_sources_taxkb_e2e.mjs` |
| `tax_kb.py::search/document`、`tax_kb_cache.py::search` | 本地序先于限量，合并序先于分页。变更排序复用相同官方请求，12366 法规和其他类型显示日期不同，只在官网当前页排序。显式本地阅读不得刷新过期全文。 | `test_search_sort_deduplicates_before_pagination_and_reuses_online_candidates` |
| `tax_kb_providers.py::_search_12366/fetch_document` | 两项 12366 专项只发受控表单，官方正文必须来自已核对的正文容器或匹配编号的动态正文，避免把错误页或导航当原文。 | `test_12366_specialized_sources_read_public_results_and_fail_closed` |

## 2026-12-08 税务知识库在线三源与全局笔记安全边界（TAX-01 / W0-4）

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `tax_kb_providers.py::ZNHD_PROVINCES`、`validate_url` | 仅对精确枚举的 36 个省级 `znhd` 主机放行 `:8443`，禁止通配符；常规 7 个官方根域继续锁定 `:443`，防止端口越权。 | `test_znhd_36_province_allowlist_ports_and_gzip_bomb_guard` |
| `tax_kb_providers.py::_run_hop` / `decompress_response_body` | HTTPS 传输层保留压缩响应原体，统一由请求 hop 限额解压一次并清除失效的压缩响应头。江苏等节点即使未请求 gzip 也可能返回压缩体，解压始终边计数至 2 MiB，避免双重解压和压缩炸弹。 | `test_default_https_transport_decompresses_gzip_once`、`test_znhd_36_province_allowlist_ports_and_gzip_bomb_guard` |
| `tax_kb_notes.py::TaxKnowledgeNotesStore` / `TaxKnowledgeNotes` | 纯标准库兼容 YAML 与 JSON Frontmatter（均属 YAML 1.2 子集），共享 `notes/*.md` 目录且跨编辑保留 `approval_ids` 收据；`lstat` 禁符号链接 + 拒覆写损坏文件 + `revision` CAS，避免引入新依赖或静默覆盖受损笔记。 | `test_notes_store_frontmatter_path_safety_and_cas`、`tests/test_tax_mcp_tools.py` |
| `tax_kb.py::TaxKnowledgeService.create_note` / `update_note` | 剥离 Frontmatter 后再过 `check_outbound_query`，防止元数据里的 24 位 hex `doc_id` 触发长编号误报，同时确保正文/标题零公司 PII；清缓存绝不删笔记。 | `test_global_notes_survive_cache_clear_enforce_zero_pii_and_detect_stale_refs` |

## 2026-12-08 Agent 等待与审计保护（BE-P4-02）

| 位置 | 原因与约束 | 守护测试 |
|---|---|---|
| `AgentGateway._wait_events` / `SQLiteRepository.scoped_event_headers` | 独立 monitor 写同一个 SQLite。等待在应用锁外，读前后重验授权，先按绑定目录过滤再分页。取消事件唤醒吊销会话。 | `tests/test_agent_activity.py` |
| `mcp/protocol.py` 订阅线程 / `AgentGateway._audit` / 支持包 | 通知从独立会话送达并与 RPC 帧串行。只传播 URI。审计记录字段名，支持包抽掉事件载荷和标识。 | `tests/test_agent_activity.py`、`tests/test_mcp_stdio.py` |

<a id="agent-guards"></a>

## 2026-12-07 本机 Agent 信任与失败边界（BE-P4-01）

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `mcp/client.py::GatewayClient.call`、`protocol.py` | 先连接现有网关再读凭据；MCP 发现可独立完成，未启动不构造 AppState、不拉起 daemon，stdout 只有协议帧。 | `test_mcp_stdio` 真实子进程与停止场景 |
| `agent_store.py::private_json`、`apply` | secret 的临时文件也须先具备私有权限；元数据 CAS 提交后才发布令牌，不能存在已发出的未授权令牌。坏原文件不是空设置。 | `test_agent_gateway` 私有权限、坏文件与 CAS |
| `agent_gateway.py::_ask`、`call` | 用户等待期间规则可被收紧，读取期间目录/身份也可变；审批后重读限制、服务前后复核 revision，避免旧授权泄漏新范围。任务先落库再显示待批。 | 五种选择、超时/吊销、deny 与读取漂移用例 |
| `agent_redaction.py::filter` | 数值外观不能证明字段是金额；动态键也可能是客户名。只信字段白名单，过滤仅作用于返回，泄漏扫描命中则拒绝整个结果。 | `test_agent_policy` 未知数字/键与扫描、真实投影零写入 |
| `agent_adapters.py::_atomic`、`apply` | Claude 用户配置位于 home，不能为保护一个文件 chmod 整个 home；写入须私有备份、意图和已知像回滚，陌生并发编辑绝不覆盖。 | 三客户端字节保留、故障注入与 pending 阻断 |
| `platform/agent_pipe.py::_descriptor`、`verify_peer`、`PipeListener` | 管道名和来源标签不是身份；只授权当前 SID 并双向核验对端进程，不允许 TCP 或远程管道降级。`PipeListener` 使用 `_winapi.CreateEventW` 手动重置 Win32 关闭事件配合 `WaitForMultipleObjects` 与 `GetOverlappedResult` 错误码校验，避免关闭与 `ConnectNamedPipe` 竞态死等或包装 `995` 取消句柄；`mcp/transport.py::connect` 使用整数 `_winapi.NULL` 调 `_winapi.CreateFile` 并对 `ERROR_PIPE_BUSY`/`ERROR_SEM_TIMEOUT` 做短窗重试；`mcp/transport.py::Channel` 关闭管道前先 `CancelIoEx` 并按 0.25s 分片轮询，避免 `poll(610)` 阻塞关闭；`cli.py::_write_json_line` 直接向 `sys.stdout.buffer` 写 UTF-8 字节，避免 Windows `cp1252` 管道输出中文触发 `UnicodeEncodeError`（`ValueError` 子类）被误报为 `INVALID_ARGUMENTS`。 | `test_agent_gateway` 管道关闭竞态、995 拦截与 Windows `connect` 重试单测、`test_mcp_stdio` `cp1252` UTF-8 单测；Windows 运行随 CI 验证 |

## 2026-12-06 税务公开知识库的出站与缓存边界（TAX-01 / BE-P4-03）

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `tax_kb_providers.py::validate_url`、`OfficialWhitelistProvider._get` | 重定向由 provider 逐跳复核，传输层禁止自动跟随；否则白名单页面可把请求弹到外站或内网。 | 白名单/重定向/循环用例 |
| `tax_kb_providers.py::check_public_resolution` | 白名单主机名解析到回环或私网即视为 hosts 篡改或 DNS 重绑定，在打开连接前阻断。解析与连接之间仍有时间窗，白名单为固定政府域名，风险接受。 | 内网解析用例（传输零调用） |
| `tax_kb_providers.py::check_outbound_query`、`TaxKnowledgeService._guard` | 命中即拒绝而非剥离，避免改写后的查询仍带残片；理由只回类别。公司清单不可读时 provider 拒绝联网，只降级本地。 | PII 与坏清单用例 |
| `tax_kb_providers.py::_Sanitizer`、`_escape_markup` | 只保留文本，丢弃全部标签、属性与链接；实体解码后的 `<script>` 文本重新转义，任何 Markdown 渲染器都读不到标签。 | XSS 用例 |
| `tax_kb_providers.py::classify` | 误判为 A 级会让解读支撑计税规则，误判为 B 级只多一次人工复核，因此无文号一律 B。 | 写穿用例 A 级断言、`link_rule` B 级拒绝 |
| `tax_kb_providers.py::OfficialWhitelistProvider.search_endpoints` | 默认空：官方检索页结构未经实站核验，宁可报告 `TAX_KB_ONLINE_SEARCH_UNCONFIGURED` 并降级，也不猜测入口。打开已知 URL 与种子不受影响。 | HTTP 契约用例 |
| `tax_kb_cache.py::doc_key_for`、`candidate` | API 只收不透明 id，未缓存文档须有检索候选，或由已缓存官网父文档的出站引用、原网址和目标哈希共同确认，路由不能被当作白名单站点任意路径的抓取代理。 | 未知 id 404 |
| `tax_kb_cache.py::_evict`、`_check_pin_room`、`set_budget` | 钉选豁免 LRU，所以钉选总量必须受上限约束，否则上限永远无法兑现。 | LRU 用例 |
| `tax_kb_cache.py::put_insight` | 失败写入在同一事务内会被回滚，置 `stale` 必须另起事务才能留下。 | `clause_ref` 用例 |
| `tax_kb.py::TaxKnowledgeService.document` | 过期但可读时返回旧全文并标 `stale`；未缓存时报 503，不返回空正文冒充成功。 | 写穿→断网用例 |

## 2026-12-09 开票草稿精确读回（AUTO-02 / BE-P4-05）

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `invoicing/useDraft.ts`、`DraftProgress.vue` | 公司切换不解除未决写锁。服务端仅保存核对摘要，重开后禁止用计划冒充读回值。只有原计划详情及成本回执能证明已回写。 | `frontend/tests/invoicing-drafts.spec.ts`、`scripts/dev/invoicing_drafts_e2e.mjs` |
| `invoicing_plans.py::build_plan` | 单票补缺或显式改码须展示并复核。只有档案确认能更新长期值，避免一次选择污染后续开票。 | `tests/test_invoicing_workflow.py` |
| `cost_reconciliation.py::_check_receipts`、`draft_estimate_targets` | 只看历史回执会永久锁行，只看销项总数会被其他票抵消。按票号与品目逐笔对平，后续确认只将本票增量加到已核销实票量。 | `tests/test_invoicing_workflow.py` 两次核销、缺票及同总量错票 |
| `invoicing_staging.py::_compare`、`list_plans` | 逐行税额精确比较防止分差相抵。列表与详情均先用 COST-08 回执判定确认状态，避免断线后误报暂存。 | `tests/test_invoicing_workflow.py` 税额抵消、重启及状态过滤 |
| `invoicing_staging.py::advance`、`cost_reconciliation.py::confirm_draft` | 分开写数量和确认结果会在断线时留下半笔业务。暂存只读回，最终以 COST-08 同次原子写入的回执认定成功。遇未知先查，不生成新票。 | `tests/test_invoicing_workflow.py` 并发、丢回执、重启及实票接管 |
| `services/invoicing_automation.py::verify_draft_exact_match` | 浏览器读回验收必须逐行核对组合品名、规格、单位与金额；子串包含会把附加材料/不同分类误当成匹配。字段身份全等，数值按 `Decimal` 允许最多一分钱误差；任一差异都不得放行。该 helper 只验证，不发起电税动作。 | `tests/test_invoicing_staging.py` 子串、字段差异、容差、非有限值用例 |
| `services/invoicing_automation.py::InvoicingAutomationService.prepare_cost_bound_selections` | COST-08 的行键和剩余数量会随成本/销项来源改变；因此准备草稿时必须在服务端重读并要求两套 revision 同时匹配，只接收 key/数量并回填身份字段，阻断调用方伪造身份或旧数量；失败时要求刷新，不能沿用旧选择。来源指纹不含截止日，`api/routes/invoicing.py` 因此要求显式日期。选行预览只读，`tests/test_cost_reconciliation.py` 检查文件不变与双版本失效。 | `tests/test_invoicing_staging.py` 来源重读、revision 冲突、危险行、超量与附加字段拒绝 |

## 2026-12-04 开票业务层的保守判定与模板列位（AUTO-02 / BE-P4-05）

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `invoicing/templates.py` 模块说明、`TEMPLATE_KINDS`、`_locate_specific_sections`、`_official_folded_line_rows` | 仓库仍不附带官方二进制模板，所有列均由表头名称动态定位（2026-12-08 依核验实表 `pt:20260401` / `mx;20250501` 扩展支持多表关联、隐藏 `excelVersion`/字典表原样保留、`1-发票基本信息` 的 `L3:O3` 四级区划合并列、特定业务表按 `Row 1` 合并区块消除重名列歧义、全文本 `@` 写入与折扣行折算正数 `折扣金额`）。对不上即拒绝，避免错列写脏。 | `test_invoicing_templates` 单表与合成同构双实表用例 |
| `invoicing/templates.py::_cell_value`、`_verify_round_trip` | Excel 以双精度存数，超过 15 位有效数字会被静默截断；19 位编码若写成数字会变科学计数。故超限拒绝、编码写文本，并在交付前重新读回核对。 | 精度与读回用例 |
| `invoicing/rules.py::_b03`、`_b04`、`_b08`；`red_letter.py::red_letter_path` | 额度口径、纳税人身份、未收录的特定业务要素及买方用途/入账标签未知时一律走更严格路径（阻断或双方确认），与「宁可空，不要脏值」一致；放宽会产生电税拒开或误红冲。 | `test_invoicing_rules` 未知状态参数化用例 |
| `invoicing/usage_risk.py::agricultural_check`、`explanations.py::POLICY_REVIEWED` | 设计源是 2022 版操作指引，扣除率、税率、编码简称未经 A 级签署，不内置任何政策数值；解释均标未复核。 | 农产品与解释目录用例 |

## 2026-12-03 成本参考 helper 收敛（BE-P2-03）

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `projections/cost_analysis.py::normalize_status_fields`、`STATUS_FIELD_ALIASES` | 工作簿重建与 `/costs` 页面读取同一份 `成本开票状态.json`，旧字段名（`locked_*`、`markup_rate`）只在当前字段为空时补入；两处各写一份时容易只改一边，导致页面与工作簿对同一旧文件读出不同快照。 | `test_summary_and_costs` 旧 SHA1 键、旧快照字段与工作簿回退用例 |
| `projections/costs.py::_decimal_text`、`_legacy_plain_reference_key` | 2026-12-15 在 `codex/v1.2-closure` 已将空白折叠分组键与 `_invoice_status()` 与 `cost_analysis.py` 统一（见 [BUG-07](../PRODUCT_BACKLOG.md#bug-07)/[BUG-08](../PRODUCT_BACKLOG.md#bug-08)），但 `_decimal_text`（默认半偶舍入，用于已保存快照文本）与 `_legacy_plain_reference_key`（保留内部不换行空格以命中旧拼写状态）仍刻意保留独立语义，避免破坏历史快照字节与旧文件读回。 | 成本状态读写与别名回归 |

## 2026-12-03 本机排障与对外支持包脱敏职责分离及随包离线文档源（WS-14）

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `services/diagnostics.py::SupportPackageRedactor`、`export_support_package` | 设置页「诊断与支持」需让本机用户看到真实的目录/日志路径才能排查目录配置错误，若直接修改 `diagnostic_summary` 会破坏用户本机可诊断性；相反，`export_support_package` 生成的是拟对外分享的压缩包，必须通过 `SupportPackageRedactor` 在导出侧集中遮盖主目录、系统用户名、公司目录名/公司名、令牌/联系方式与大写 18 位税号，同时大小写敏感保护小写 `sha256` 与 `target_<hex>` 不被误伤，并在清单与 UI 附 `SHARE_REVIEW_NOTICE` 提醒分享前人工复核残留片段。 | `tests/test_ws14_about_and_redaction.py`、`tests/test_api_contract.py` |
| `src/invoice_hub/about_documents.py`、`services/about.py`、`release/build_core.py` | 若由后端直接读取仓库根目录 `CHANGELOG.md` 展示「更新日志」弹窗，一方面会将数千行面向开发者的工程技术流水直接暴露给终端会计用户，另一方面测试临时根目录及部分精简环境并不含仓库根文档；将其内聚于包内 `about_documents.py` 并把 `PRIVACY.md` 与 `NOTICE` 纳入 `INCLUDE_FILES` 与双平台验包清单，既保证所有正式包和合成测试零网络离线一致可读，又能按面向用户的四类亮点精炼呈现。 | `tests/test_ws14_about_and_redaction.py`、`tests/test_release.py`、`tests/test_website.py`、`tests/test_tauri_windows_portable.py` |
| `frontend/src/components/SettingsAboutPanel.vue`（`.settings-about-update-box`） | `WS-13` 在 `frontend/tests/settings.spec.ts` 建立了硬性去噪守护：主设置区任何时刻（包含点击检查更新发现新版本展开详情后）不得出现裸露 `<code>` 或位于默认折叠 `<details>` 之外的 `dl.settings-kv`；新版详情使用轻量 `.settings-about-update-box` 容器展示版本与 SHA-256 而不引入 `dl.settings-kv` 或 `<code>`，保证结构不变量在发现更新前后均成立。 | `frontend/tests/settings.spec.ts` |

## 2026-12-02 库存与开票预估物理隔离、409 纪元拆分与同口径合同价对照（COST-08 / COST-05）

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `services/cost_reconciliation.py::STOCK_INVOICING_FILE`、`CompanyCostService._fingerprint` | 手填开票预估代表“开票前或销项未归档时的临时估算”，若写回 `watch_dir/成本开票状态.json` 会触发活动 `MonitorDaemon` 文件事件并污染经典 v1 已开金额快照；若纳入 `CompanyCostService._fingerprint` 则每次手填都会令定价规则预览、归档与迁移快照无故 `409` 失效。因此将其独立置于 `<company_root>/成本开票预估.json`（与 `库存科目对照.json`、`服务成本归集.json` 同级），且 `cost_reports`、`cost_inventory`、`bank.vouchers` 完全不读取该文件，从物理路径上保证预估零污染会计与毛利真值。 | `tests/test_cost_reconciliation.py`（断言 v1 快照/XLSX 原字节不变、V2 毛利与账面库存零变化） |
| `services/cost_reconciliation.py::_reconcile_row` / `save` / `acknowledge` | 销项发票已存在但票面数量未识别（`out_text is None`）时不能当作 `0` 与手填对平，否则会掩盖漏识别并静默核销；必须进入 `needs_review` 标红阻断。用户按历史 `pricing_date` 查看并保存时，`visible_keys` 之外的未来月份品目预估必须原样合并保留，避免查看历史截止日误删新近录入；而可见行一旦恢复一致或差异值改变，旧 `acknowledged_diffs` 立即淘汰，确保新差异必定再次弹窗提醒。 | `tests/test_cost_reconciliation.py`、`scripts/dev/cost_v2_e2e.mjs` |
| `frontend/src/components/CostStockInvoicing.vue`（`companyEpoch` vs `generation`） | 保存或确认遇到 `409 COST_V2_CONFLICT` 时需立即调用 `await load(true)` 刷新底表并保留用户未保存草稿；`load()` 会自增读取代数 `generation`，若写操作 `finally` 也按 `mine === generation` 守卫就会漏掉 `saving = false` 复位导致保存按钮永久锁死。拆分为仅随公司/目录切换递增的 `companyEpoch` 与读取代数 `generation`，并在 `await load(true)` 之后再写入 `409` 错误横幅，兼顾跨公司迟到隔离、冲突原因可见与草稿不丢失。 | `frontend/tests/cost-stock-invoicing.spec.ts` |
| `services/cost_pricing.py::normalize_contract_reference` / `calculate_price` | 合同约定价可能是含税价或除税价；若混用口径直接作差会产生约 `13%` 的虚假税率偏差。强制显式声明 `price_basis` 并只与同口径报价单价比较，且仅输出 `contract_reference` 对照信息与解释步骤，绝不反向篡改规则算出的报价金额。 | `tests/test_cost_reconciliation.py`、`frontend/tests/cost-stock-invoicing.spec.ts` |

## 2026-12-01 工作区嵌入防套娃四层护栏、设置外链与更新键联动

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `frontend/src/main.ts::mountWorkspace`、`frontend/src/components/ClassicModuleView.vue::onFrameLoad`、`web/static/js/workspace-embed.js`、`web/static/js/common.js` | 经典设置页仅在 URL 带 `workspace_embed=1` 且命中白名单路径时隐藏 `.topbar` 并注入桥接脚本；一旦子帧跳往 `/website/`（其「返回工作台」原指裸 `/settings#about`）、`/backend`、`/` 或 `/workspace/*`，就会在 `v-show` 常驻子帧内露出经典顶栏或二次挂载完整 Vue 工作区形成“套娃”。四层纵深防护确保结构上不可能套娃：（1）`main.ts` 检测 `window.self !== window.top` 时将路径交回同源 `window.top` 并拒绝挂载 `App.vue`；（2）`ClassicModuleView.onFrameLoad` 对每次加载核验同源路径与 `workspace_embed=1`，越界路由交还外层并重置子帧、漏参经典页原地补齐参数；（3）`workspace-embed.js` 在捕获阶段统一拦截全部 `/workspace*` 链接并在 `window` 冒泡阶段兜底拦截 `/website/` 与 `/backend`；（4）`common.js` 在 `.module-frame` 内首屏被动隐藏 `.topbar`。 | `tests/workspace_embed.test.cjs`、`frontend/tests/modules.spec.ts`、`tests/test_workspace_frontend.py` |
| `platform/windows.py::open_local_browser_page`、`services/settings.py::open_local_page`、`services/about.py::open_about_link`、`web/static/js/page-settings.js` | `open_external_url` 必须保持纯 HTTPS 且拒绝相对路径（`test_api_contract.py` 锁定 `/api/v1/about/links/website` 返回 400），而 Tauri `main.rs::on_new_window` 拒绝除发票打印外的一切 `target="_blank"` 弹窗；因此新增独立的 `open_local_browser_page`（仅允许回环主机 + `website\|backend` 固定枚举，经 `host_rpc.child_environment()` 剥离宿主令牌启动系统浏览器），并为 `open_about_link` 增加 `releases`（校验 `release_notes_url` 属于 `UPDATE_ALLOWED_HOSTS` 后打开，否则回退 `RELEASES_URL`），同时让 `installMacUpdate` 在无 `window.invoiceHubMac` 时调用 `POST /api/v1/update/install` 对接 Tauri 宿主委托更新。嵌入态 `/skins` 由 `api/workspace.py` 注入 `#embeddedSkinsBackLink` 且 `App.vue::navigate` 在 `route.fullPath === nextTarget` 时显式调用 `modules.open`，消除二次往返 `/skins -> /settings#appearance` 路由空操作死胡同。 | `tests/test_api_contract.py`、`website/tests/demo.test.cjs`、`tests/test_workspace_frontend.py` |
| `frontend/src/components/WorkspaceSettings.vue`、`Settings*Panel.vue`、`CompanyPanel.vue`、`ShutdownDialog.vue`、`WorkspaceModule.vue`、`stores/workspace.ts` | 全局设置中心原生 Vue 化与去代码块化重构（WS-13）彻底移除 `/workspace/settings` 的 `ClassicModuleView` `iframe` 与 `100dvh` 双层滚动，收拢为[设置注册表](../SETTINGS_ARCHITECTURE_DESIGN.md#sections)驱动的单滚动视图，并将所有开发态路径墙/PID/锁文件/原始摘要 `<pre>` 收入默认折叠 `<details>`（主区零裸露 `<code>` 与顶部只读 KV 表）。加载单据状态使用 `/api/v1/documents/state?selection_only=true`，防止仅打开设置页就触发无关出库目录扫描；全部 13 分类以 `v-show` 保活并在各子面板用脏草稿守卫隔离 SSE 刷新，防止覆盖用户未保存的目录/单据/OCR/服务器来源/临时识别/标签编辑；非隔离皮肤启用前经 `prepareSkinStylesheet` 预加载 CSS；`ShutdownDialog` 新增可选 `directBehavior` 支撑设置运行页按已记住偏好单次提交并在失败时回退确认模式（不自动重发），左栏电源键保持始终确认；`SettingsCompaniesPanel` 通过 `workspace.openCompanySection`（一次性 `pendingCompanySection` 信号，由 `CompanyPanel` 在挂载与变更时消费）保证即使目标公司标签尚未挂载也能精准落地至其「设置」分区，同时严守多公司隔离不跨公司写盘；`SettingsPreferencesPanel` 通过 `workspace.stickyHScroll` 实时控制 `App.vue` 底部常驻横向滚动条挂载并支持隐藏列与侧栏布局恢复。 | `frontend/tests/settings.spec.ts`、`frontend/tests/app.spec.ts`、`tests/test_workspace_frontend.py` |
| `frontend/src/stores/system.ts`、`frontend/src/App.vue::onUpdateLinkClick` / `scrollSettingsToTop`、`frontend/src/components/InvoiceTagsEditor.vue::refreshUsage` | 左栏 `↑`（`.rail-link--update`）此前未读取 `/api/v1/about` 导致无更新也常亮绿标，且外层已在 `/settings#about` 时重复点击因 `route.fullPath` 未变成为死按钮。`system.refresh()` 以非致命 `.catch(() => null)` 读取纯本地 `/api/v1/about`（兼容未 mock 该接口的旧测试）并监听 `updates.checked` SSE，仅在 `available` 时显示绿标与圆点；点击时无论路由是否已在 `/settings#about` 均激活原生设置 `#about` 分类并滚回顶部。`InvoiceTagsEditor` 的「更新使用计数」补充 `aria-busy` 与 `toast` 提示。 | `frontend/tests/app.spec.ts`、`frontend/tests/settings.spec.ts` |
| `frontend/src/stickyHScroll.ts`、`frontend/src/components/StickyHorizontalScrollbars.vue`、`web/static/js/common.js::bindStickyHorizontalScrollbars` | 宽列表容器（`.directory-invoices-wrap`、`.overview-table-wrap`、`.payroll__scroll`、经典 `.document-preview-scroll` / `.table-shell` 等）无 `max-height` 时原生横向滚动条落于表格底端，长列表需大幅下滚才能拖到；且若改用第二个原生 `overflow-x: auto` 影子 div，在 macOS 默认“滚动时显示滚动条”设置下会被系统隐藏并在惯性滚动时出现双向事件回环抖动。因此改由单点浮层轨道 + 指针捕获滑块（不包裹/改写 `<table>`、不拦截普通纵向 `wheel`、按 `rect.bottom <= effectiveBottom + 2` 在触达列表底端时无缝隐藏交回原生滚动条）；`MutationObserver` 过滤 `[data-sticky-hscroll-root]` 自身变更且 `rAF` 调度采用独立 `scheduled` 标志避免同步回调卡死锁。 | `frontend/tests/sticky-hscroll.spec.ts`、`tests/test_frontend_contract.py`、`tests/test_workspace_frontend.py` |

## 2026-11-26 工作区 Phase 2：只读检索不建状态目录与无依赖二进制流导入

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `services/workspace_search.py::WorkspaceSearchService`、`api/routes/workspace_search.py` | 跨公司全局搜索与侧栏项目索引发生在普通 GET 请求中，绝不能扫描源盘或构造 `MonitorState`（否则会为未同步目录凭空创建 `runtime/targets/<id>` 并拖慢甚至破坏只读契约）；仅通过 `generations.resolve(...).is_file()` 读取已建投影，并从 `项目归属.json.invoices` 的 `{project, updated_at}` 字典安全提取项目名。 | `test_workspace_search_and_files.py`、`frontend/tests/workspace-phase2.spec.ts` |
| `services/workspace_files.py::WorkspaceFileService`、`api/routes/workspace_files.py::_read_bounded_stream` | 生产锁定运行时（macOS/Windows `requirements/*.lock`）不包含 `python-multipart`；文件上传复用 `request.stream()` 有界二进制流（单文件 50 MiB 上限）与 `O_EXCL` 无覆盖写入，无需新增任何第三方依赖，且批量上传中途失败时前端立即从待导入队列剔除已成功文件并刷新剩余预览，防止重试重复生成副本。跨设备或无硬链支持的文件系统回退移动直接走 `O_CREAT \| O_EXCL \| O_NOFOLLOW`，绝不回退到会覆盖目标的 `os.rename()`。目录列表先应用文件名/扩展名筛选再受 2000 条响应上限截断（另设 10 万扫描安全阀），保证大目录超前 2000 项文件仍可通过检索直达。单文件纯大小写重命名必须先以 `lstat` + `os.path.samestat` 核对目标不是链接且确为同一 inode 才允许 `os.rename`，防止大小写敏感盘上静默覆盖同名异大小写文件。跨目录移动与回收站计划均将解析后的源/目标目录路径哈希与 `(dev, ino)` 身份绑定进 `plan_hash` 并在锁内复核，执行期间逐文件追加 fsynced `.jsonl` 意图与观察日志、中断由只读 `GET` 回放恢复且不重做；跨目录移动已手改发票时必须先持久化目标 `manual_overrides.json`（目标状态目录尚未初始化时为此显式写操作创建并纳入排好序的双侧锁）再删除源条目，防止用户手改字段静默丢失。`DirectoryPanel.vue` 区分 `INVOICE_DIRS` 与 `REFRESHABLE_ROLES`，使 `general` 普通资料目录默认呈现 `WorkspaceFileBrowser` 而非空发票表，同时发票目录仍以 `DirectoryInvoices` 为默认视图且非监控发票目录继续在后端 `_assert_mutate_allowed` 与前端 `sourceActions` 双层守卫下保持只读。 | `test_workspace_search_and_files.py`、`frontend/tests/workspace-phase2.spec.ts`、`test_appstate_service_wiring.py` |
| `monitoring/state.py::EDITABLE_FIELDS` / `MANUAL_OVERRIDE_FIELDS`、`services/invoice_list.py::update_manual_fields`、`frontend/src/components/InvoiceManualEditModal.vue` | `MONITORING.md` 明确将 Excel 自动同步（`sync_excel_manual_edits`）限制为 `销售方/开票金额/发票号码` 三字段，避免工作簿其它列差异被静默提升为权威手改；显式 API 手改编辑器使用独立的六字段常量 `MANUAL_OVERRIDE_FIELDS`，且前端弹窗同时提交展示行的 `source_path` 与 `target_id` 并在 `sync_write_lock` 内校验，防止后台同步增删行导致 `invoice_key` 偏移而误改其它发票。 | `test_workspace_search_and_files.py`、`frontend/tests/workspace-phase2.spec.ts` |
| `services/company_registry.py::CompanyRegistryService.update_company` | 合并提交公司根目录硬盘改名与 `subdirs`/`taxpayer_periods` 更新时，必须先完整校验全部字段（含自定义目录冲突与重复纳税人月份）再执行 `rename_company_root_with_overrides`，并将后续全部写盘路径纳入回滚保护，避免校验报错绕过回滚导致硬盘改名后清单仍指向旧路径。 | `test_company_crud_and_search.py` |

## 2026-11-26 工作区 Phase 1：公司级 CRUD 守卫与查询契约兼容

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `services/invoice_list.py::filter_invoice_items` / `sort_invoice_items` 与 `frontend/src/components/DirectoryInvoices.vue::queryFilters` | 经典 `/api/v1/invoices` 契约测试明确锁定 `search_scope=invoice\|filename\|all` 仅按单子串匹配公告字段（不搜 `buyer`、不跨字段分词），而工作区开具发票与深度查询必须支持搜购买方、项目、金额、税率及空格多词 AND；保留三项旧 scope 语义不变并新增 `workspace`/`party`/`buyer` 范围，在消除真实查询缺陷的同时零破坏经典契约。`DirectoryInvoices.vue` 排序为 `invoice_date` 时仅把 `date_sort` 放在末尾且省略冗余 `sort_by`，维持既有 `endsWith("date_sort=asc")` 前端契约并仅在按金额排序时发 `sort_by=amount`。 | `test_api_contract.py`、`test_company_crud_and_search.py`、`frontend/tests/directory-preview.spec.ts`、`frontend/tests/workspace-crud-search.spec.ts` |
| `services/company_folders.py::_company_trash_plan` / `trash_company` / `rename_company_root_with_overrides` | 外部导入目录（`location="external"`）物理上不属于公司根目录树；公司级回收站删除必须显式列示并完全隔离外部目录，绝不能误删外部文件，且仅调用原生 `move_to_trash` 禁止永久删除降级。公司根目录硬盘重命名会导致所有公司内子目录路径及对应 `TargetProfile.id` 同步变化，必须一次性锁齐全部已有状态子目录并迁移每份 `manual_overrides.json`，登记写盘失败时完整回滚改名与覆盖，防止用户手改字段丢失。 | `test_company_crud_and_search.py`、`frontend/tests/workspace-crud-search.spec.ts` |
| `services/company_detection.py::_inspect` / `register` 与 `frontend/src/components/DirectoryInvoices.vue`（`effectiveFolderRole` 与 `sourceActions` 门禁） | 登记已有公司资料夹顺带发现的 `extra_folders` 必须排除点目录、内部做账目录及链接并将其实时目录身份纳入 `plan_hash`，防止检测与确认之间被替换为软链接。工作区自定义进项/销项文件夹须通过 `effectiveFolderRole(subdir, dirKey)` 而非硬编码标准键启用购买方提示和项目列，且非监控目录严格通过 `sourceActions`（`!read_only`）屏蔽单行预览/打开原文件/在文件夹中显示，遵守 `BOOKKEEPING.md` 只读行边界。 | `test_company_crud_and_search.py`、`frontend/tests/workspace-crud-search.spec.ts`、`frontend/tests/directory-preview.spec.ts` |

## 2026-11-25 公司自定义与默认文件夹全生命周期及基准功能指向

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `services/company_folders.py::_try_profile_lock`、`services/company_folders.py::_rename_disk_with_overrides`、`services/company_registry.py::_public`、`targets/companies.py::resolve_external_folder`、`services/company_directory_guard.py::external_path_snapshot` | `MonitorState.__init__` 会自动调用 `ensure_dirs()`；对从未同步过的文件夹执行预览/改名/移入回收站时，必须先判断 `Path(profile.state_dir).is_dir()` 再取锁，禁止为未同步目录凭空创建 `runtime/targets/<id>`。硬盘重命名会改变目录对应的 `TargetProfile.id` 与源发票绝对路径，必须在锁内将原 profile 的 `manual_overrides.json` 按相对路径重写键名并原子迁移至新 profile（清单保存失败同时回滚目录名与手改文件），保证 `AGENTS.md` 用户手改字段不因目录改名断开。隐藏默认槽位时仍在 `company["subdirs"]` 保留 6 类标准键并加 `hidden: true`，确保下游总账/成本/凭证草稿查询不会因缺键 `StopIteration`。外部导入路径仅在导入时规范化保存，事后读取/改名/回收站/归属 lookup 必须先经 `external_path_snapshot` / `external_path_is_real_dir` 逐前缀 `lstat` 验证，不得先调用 `canonical_path` 跟随链接；自定义 `payroll_social_dir` 预览传 `include_saved=False` 严格隔离公司 `申报数据.json` 已确认月份，前端同时保留并标红展示 `checks_ok=false` 与失败明细。 | `test_company_folders.py`、`frontend/tests/company-folders.spec.ts` |
| `services/company_views.py::same_number` | 必须先校验两侧目录的基准 `role` 是否均属于发票类（`INVOICE_DIR_KEYS`），再判断同公司 `COMPARE_RELATIONS` 勾稽组合，否则「成本发票 vs 银行流水」这类非发票目录组合会被误判为 `COMPANY_COMPARE_UNSUPPORTED` 而非 `COMPANY_COMPARE_INVALID`。 | `test_company_same_number.py`、`test_company_folders.py` |
| `frontend/src/components/DirectoryPanel.vue`（`editTarget`/`deleteTarget` 快照与 `watch`）、`frontend/src/components/CompanySettings.vue`（`baseSubdirs` 快照同步）与 `frontend/src/stores/workspace.ts::closeDirectory` | 编辑/删除弹窗提交后 `companies.load()` 刷新公司对象会立刻触发 `DirectoryPanel` 的 `companySourceKey` 监听并置空 `directory.value`；若弹窗用 `v-if="editOpen && directory"` 绑定，会在 `emit("done")` 前提前卸载弹窗并吃掉关闭/关页回调。弹窗独立快照目标且由 `closeDirectory` 按 `tabId({ kind: "directory", ... })` 同步关闭目录页、比较页、侧栏 `dir:` 置顶与比较基点。`CompanySettings` 在同公司保持常驻，用 `baseSubdirs` 区分未编辑映射与人工草稿：外部改名/晋升后自动刷新未改动项，并阻断已过期人工映射草稿静默覆盖新路径。 | `frontend/tests/company-folders.spec.ts`、`frontend/tests/company-setup.spec.ts` |

## 2026-11-24 OFD 开发包定位、发布验包门禁与多页预览防并发冲突

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `services/ofd_rendering.py::OFDRenderer.__init__` / `verify_ofd_component`、`scripts/dev/tauri_dev_app.py` | 本地 macOS 开发包携带 `invoice-hub-build.json`（无 `invoice-hub-package.json`）并运行在仓库 `.venv` 下，无法在 `.venv/components/ofd-preview` 找到组件；由开发启动器导出绝对路径 `INVOICE_HUB_DEV_OFD_COMPONENT` 指向 `runtime/components/ofd-preview` 并继续走完整清单/指纹/SHA-256 校验，而正式发布模式（含 `invoice-hub-package.json` 或 `INVOICE_HUB_RELEASE_MODE=1`）始终忽略该变量并由双平台验包器强制检查内嵌 `components/ofd-preview`。 | `test_ofd_rendering.py`（dev/release 分支与平台/哈希校验）、`test_tauri_dev_app.py`、`test_tauri_windows_portable.py`、`test_macos_release_contract.py` |
| `services/file_preview.py::create_job(allow_system_open=False)`、`services/sources.py::preview` | 服务器只读预览不暴露本机缓存路径与“系统打开”入口，传 `allow_system_open=False` 去除无效的系统打开提示，同时保持本地监控目录与经典页原提示不变。 | `test_ofd_rendering.py`、`test_server_sources.py` |
| `ServerPreviewDrawer.vue`、`SourcePreview.vue`、`ServerSourcesPanel.vue` 的多页 OFD 跳转与 `onImageError` | `OFDRenderer` 进程全局只允许单 worker（`_RENDER_SLOT`），多页 OFD 并发渲染缩略图 `<img>` 会立即撞上 `422 ofd_renderer_busy`；改用页码按钮按需单页请求，并在图片加载失败时探测后端 JSON `detail`（仅 `404/410` 触发单次会话重建）。 | `frontend/tests/server-sources.spec.ts`、`frontend/tests/directory-preview.spec.ts` |
| `storage/source_adapters/sftp.py::_ssh_agent_auth_message`、`services/sources.py::add`、`ServerConnectModal.vue::submitAdd` | 桌面 `.app` 进程默认 `SSH_AUTH_SOCK` 常未加载用户私钥，笼统报错难以排查；通过非交互 `ssh-add -l` 区分无 Agent / 空 Agent / 公钥被拒，并在添加 SFTP 后自动触发主机指纹 `probe` 且规范化非根尾斜杠（仍拒绝 `..`、`//` 和相对路径）。 | `test_sftp_source.py`、`test_server_sources.py`、`frontend/tests/server-sources.spec.ts` |

## 2026-11-23 解析器版本重算、成品油归类与工作区重算

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `storage/generations.py::parser_versions_stale`、`monitoring/sync.py`、`company_views.py::directory_freshness` | 程序升级改进提取/分类/成本规则不会改变源发票 `mtime_ns/size`，旧目录（如升级前无 manifest 或旧 `parser_versions`）会一直展示过时空白结果；检测版本变化触发一次增量重建并由 `ParseCache` 复用未变种类，稳态周期不重解析，手改覆盖仍保留。 | `test_monitor_sync_auto_rebuilds_when_parser_version_changes_or_manifest_missing`、`test_parser_version_change_marks_non_monitored_directory_stale_and_refresh_rebuilds` |
| `services/document_index.py::CACHE_VERSION = 3`、`extraction/classification.py::BUSINESS_TYPE_REFINED_OIL` | 登记「成品油」特定业务类型后，原有成品油票的 `business_type` 从“标准电子发票”变为“成品油”；必须递增单据缓存版本使旧记录重新提取，且仅按坐标/显式结构化字段归类，拒绝公司名或商品名误触发。 | `test_refined_oil_business_type_uses_context_not_company_or_item_names` |
| `DirectoryPanel.vue` / `CompanyDirectories.vue` 的 `rebuildActive` | 活动监控目录共用 `POST /api/v1/bridge/rebuild`（与经典页及 monitor 写锁一致），成功后派发 `workspace:company-refreshed` 通知同页列表与摘要；切换公司/目录或卸载时按 `rebuildGeneration` 丢弃迟到响应。 | `selection-summary-and-refresh.spec.ts` |

## 2026-11-23 服务类型先于库存分组

| 文件与符号 | 原因与不变量 | 守护 |
|---|---|---|
| `vouchers.build_drafts` 的品目分组、销售和历史数量 | 原票服务名可能包含“盘螺”；必须先按公司标准名链定类型，再调用库存品类匹配，避免金额、单位和服务数量进入购入/出库/期初更正与销售成本。服务名称只在原票依据披露。 | `test_voucher_item_types` 的混合票、别名、历史和混合销项 |
| `voucher_items.non_stock_account` 与空编码行 | 旧库存映射/钢材品类习惯不证明服务应入库；只接受精确已确认可用非库存科目，缺失或冲突保留原票金额与借贷平衡，让共享 validator 阻断审核导出。 | 两入口对照、库存/不可用/矛盾映射、审核及整月导出 |
| `company_views._voucher_invoice_inputs`、`prepare` 前后读取 | 完整代际 CSV 与人工状态位于不同目录；必须成对携带并在本次生成复核状态原字节和目录身份，避免选错公司、用错代际父目录或覆盖已变化来源下的原审核表。 | API 来源切换/改记入期、坏/未来状态、生成期间目录替换 |
| `vouchers` 的零税额分支与库存编码复用 | 零金额税额行会被正金额 validator 拦截；隐式库存解析可能已返回完整科目名，再拼名称路径会丢编码。分别省略零税额行、复用已解析编码，保持校验和确认优先级。 | 零税额 200+30、纯货物和服务库存对照冲突 |

## 2026-11-22 局部 DOM 与浏览器夹具清理

- `page-index.reconcileInvoiceRows`：位置键来自投影下标，不能单独代表一张票；节点必须绑定目标与源路径，内容不变时才复用，避免 SSE 读回使焦点/内部滚动丢失或将旧复选框移交给其它文件。批量勾选只改属性，节点缓存限当前页；失效节点先移除，避免替换相邻行时搬动未变化的焦点行。
- `page-index.refreshAll`：未保存目录会抑制例行成功横幅，不能因此一直保留旧读取失败提示；只有曾失败且完整读取恢复时显示恢复与待保存说明，普通草稿提示不被重复覆盖。守护为 Node 恢复回归与真实浏览器一次 503 后恢复。
- `browser_e2e_support`：真实 context 的 SSE 必须先关闭，夹具才能正常退出。父进程持有临时根并在子进程收束后清理，强制终止不遗留投影；环境剥离宿主配置/令牌覆盖，CDP 只关闭本次 context。日志/trace 限合成资料。
- `browser_e2e`/`classic_home_fixture`：重复是独立运行而非失败重试；故障只注入开发夹具的 JS，且必须失败于指定 DOM 身份断言，不能把依赖缺失、启动失败或其它错误当作守护有效。守护为 `test_browser_e2e.py`、三组浏览器及 `--verify-refresh-guard`。

## 2026-11-21 服务毛利与价格证据

- `cost_item_types._preview/save`：类型沿别名最终标准名保存，让货物/服务消费者一致；保存走原品目表迁移/工作簿链并取 monitor 的捕获 profile 同步锁，防并发汇总盖掉人工类型。坏状态/未知结果不当空重写，守护归类HTTP、旧快照与别名组回归。
- `cost_reports._service_margin`：仅明确 service、同月非空项目与人工成本匹配，缺成本不可当零；避免把费用/资产或未归属收入拼成利润。守护同月双项目、跨月、明确零/缺失、来源过期、来源追溯与货物成本不变。
- `cost_reports._uniform_markup`：必须使用原月实际成本，未知/排除样本阻止对全期间的一致判断；只展示样本证据，不推断税务违法或自动改价。`_alias_candidates` 保留规格E与单位边界、限制比较次数，不把名称相似当作已确认同物。守护期间、未知成本与规格差异测试。
- `CostAnalysis.load`：新查询先移除旧结果，失败不把上一期间利润留在新日期下；映射/卸载作废迟到响应。`CostItemTypes` 保留过期草稿但撤销预览，未知写入仅成功读回解锁；守护Vue与故障注入浏览器回归。
- `CostServiceCosts/CostInventorySetup`：共享归类保存会更新来源版本，旧预览必须作废、已编辑草稿保留并显式重新读取；预览/写入响应同时绑定公司代际，卸载/映射切换后不回填。守护迟到预览、共享保存作废与未知结果只查询的Vue用例。

## 2026-11-21 旧加价率迁移与前端确认链

- `CostQuote.openArchive/confirmArchive/checkArchive`：未知 PUT 可能已经落盘，必须锁定新预览/新 ID；查询提示独立渲染，防后续试算清错时丢掉恢复入口。`CostRules/CostItems` 监听成功 GET 替换的快照对象，而非只看 revision：未落盘失败也可能读回原版本，不能永久锁死；缺失快照不解锁，所有旧预览失效并按 generation 丢弃迟到结果。守护 `cost-v2.spec.ts` 的未知归档重试/查询失败、同版本恢复、公司切换与迟到预览回归。
- `company_costs._preview/_quote` 的 `legacy_migrated`：上游为用户在迁移页确认的列表，下游报价/试算/归档不再读时套用这些 v1 人工加价率。省略字段沿用已保存列表，防普通规则编辑意外复活或丢弃旧加价率；列表进入 preview_hash 防确认后被替换。守护转换/不沿用/后续编辑保留/显式清空复活回归。
- `CostItems.previewMigration`：保存列表取已迁移与本批的并集，防分批迁移时前一批回退到 v1；已有不限期单行规则的品目只记迁移不再新增规则，避免同层生效期重叠被拒。`issued()` 有销项实际时不加手填快照，防重复计数。
- V2 写入组件统一：409 先重读再显示原因（否则成功读回会清掉冲突说明），网络/5xx 标未知并锁定写入，直到一次成功读回；`CompanyCostsV2` 换公司时丢弃迟到响应，防别家公司价格残留。`costV2.unitCost` 只缩短 50 位结存单价的显示（字符串四舍五入），精确值留在 title 且从不回传。

## 2026-11-21 显式库存、固定归档与毛利守恒

- `stock_mapping.resolve_stock/journal_stock`：上游为已确认对照/期初和账套读回，下游 V2/比较/草稿必须同科目同口径；没有期初不能假定账面为零，重叠导出无来源行ID不能猜去重，单位/数量方向不明不能建立余额。守护显式差额、缺月、重叠、共享草稿及单位冲突回归。
- `CostInventoryService._preview/save` 与 `company_inventory`：品目别名在预览中展开，保证 CSV/CLI 原名与 V2 标准名同源；确认基线固定发票滚动起点，防查询起月变化掩盖旧差额。配置按成本锁→草稿锁保存、来源指纹复核/目录身份替换和读回；`vouchers.build_drafts` 拒绝与旧人工习惯冲突，且禁用确认期初的自动数量纠正。守护重绑、比较/草稿一致与无调整回归。
- `CostRecordService.save/_state`：上游是一次确认的报价/试算，下游历史查询与导出要保留原价，源变化后同ID原请求只返回旧回执；独立根目录历史读取不依赖发票目录还在。内容 hash 与结构校验共同防损坏记录导致错误导出，hash 不等于签名。守护原请求重放、源移走、异内容拒绝/并发CAS、重算校验后坏结构回归。
- `cost_reports.build_margin_report/read`：上游为原品类月销售成本，下游四维分析只分摊同一总额；累计数量到分再作差防逐行舍入丢分，不生成规格库存。当前月截今天并标暂计，服务人工成本单列，非货物收入排除，防未来销项/未知成本被当已实现利润。守护多客户/项目/规格分位守恒及当前日期回归。
- `cost_export.quote_workbook`：只消费已确认归档，不读取当前规则重报价；所有金额/用户文字写文本，防Excel精度损失或公式前缀执行。守护试算前后、原市场来源、字面公式及导出无写盘回归。人工服务成本预览保存守护源说明/有界金额/修订失效，不读取工资推算成本。

## 2026-11-20 阶梯阈值与市场底线

- `cost_pricing.calculate_price`：金额阶梯由请求显式提供基准金额，不能从报价结果反推，否则折扣与档位自指，preview/save 可能不一致；从零有序半开区间确定唯一整行档位。守护数量边界、显式金额、未知成本固定档与坏档位回归。
- 同函数市场分支：用户输入的市场价有明确来源及有效期，缺失/过期不回退猜价；最低加价是硬底线、minimum_margin 是建议提示，取整后必须再守底线，必要时优先于尾数。守护市场上下限、有效期边界、含税总额守恒、零/未知成本与取整分差回归。
- `CompanyCostService._quote/_preview`：基准金额与市场证据通过完整 lines 进入原 preview_hash；修改证据来源即使不改变报价金额也要重新确认。证据不写入规则文件。守护 HTTP 422、证据/金额变更 409、只读和旧三件套不变测试。

## 2026-11-19 成本 V2 的只读与保存保护

- `CostProjectionService.read_pricing_inputs`：从完整代际读取旧行快照，不走旧页面的 schema 修复路径；日期坏行保留给库存排除，不能静默丢掉后声称完整。守护成本 V2 无写入/坏代际及库存排除回归。
- `CompanyCostService._context/_snapshot`：活动 monitored 徽标不等于来源已同步；结存取品类月末加权，任何历史卖超/排除/过期都不可回退成历史均价冒充结存。生成的 v1 默认率不迁移成手工规则，否则客户层永远被遮蔽。守护 active/inactive 来源失效、低高价滚动、规格共享、历史身份与旧行迁移测试。
- `CompanyCostService.save`：规则独立文件避免 monitor/v1 重建冲掉人工设置；确认后重新试算并复核目录与来源，替换时用原目录身份，读回确认结果。实际销项和手填快照不得双计，规则不得改写已开金额。守护无写入、旧快照、同进程双提交、目录晚替换/链接及旧确认重放测试；外部 CLI/编辑器不属于该锁的事务范围。
- `cost_pricing.calculate_price/select_rule`：含税价为权威时从含税总额反算税额，避免已舍入除税单价往返多一分；旧行只读迁移优先于客户默认，显式 V2 line 可覆盖它。守护 100×3 含税合同价、分数数量、层级/生效期与特殊计税未知测试。

## 2026-11-19 反馈隐私与外部写入保护

- `FeedbackService.configuration/submit`：About 只取四项环境字段，默认不发送；意图先持久化，重放/重启只读回执，避免中转或 GitHub 已创建后因断线重复创建。receipt 绑定原中转，防止配置变化把旧查询秘密发给新服务。守护 `tests/test_feedback.py` 的隐私、断线/重启、重复/并发用例。
- `integrations/feedback-relay/relay.py::Relay.submit/finish`：固定 API 接收服务端令牌，不能交给客户端；预留与限流同一 SQLite 写事务，原 HTTP 超时后的晚到成功仍可查询，重启留下的 sending 不能当未发送。匿名内容打断 @ 提及，防止反馈入口直接通知任意 GitHub 用户。守护反馈协议、限流与未知不重放测试。
- `FeedbackDialog.submit/lookup`：未知响应锁写、只 GET 原编号；正文文本渲染，草稿只在内存，缺中转时不伪装在线成功。App `navigate` 只把受校验的设置导航变成外壳对话框，避免替换缓存 iframe 丢设置草稿。守护 `feedback.spec.ts` 与原桥接回归，真实浏览器另验。

## 2026-11-19 候选与工资确认保护

- `company_detection._inspect/register`：同类多候选只让用户选择；plan_hash 绑定全部候选身份及最终映射，未选不登记，同名替换不沿用旧确认。`CompanyCreateForm` 只发送非空选择，根路径改变/迟到响应不能借用旧计划。守护 `test_api_companies.py` 多候选/标准目录/同名替换与 `company-setup.spec.ts`。
- `bank.salary` / `company_salary.save`：工资表是证据，前端脱敏行不是计提输入；保存时重解析并检查明确年月、逐行金额与合计，确认只补明确费用科目。工资/社保共用原税文件 SHA 与写锁，坏工资不能被社保保存覆盖。守护 `test_company_salary.py` 伪造行、损坏、并发/原表/目录替换与超限测试。
- `bank.vouchers.prepare/build_drafts`：原表改变则停止生成；应发计提只借费用/成本、贷工资，不依据实发/扣款再生成付款或社保代扣，避免和已有社保个人部分分录重复。已入账月跳过，缺科目沿用审核阻断。守护工资页面/CLI一致性、入账月/社保并列与缺科目测试。
- `CompanySalary`：未知保存只能读取结果；公司/来源切换丢弃旧响应，关闭完整显示时立即隐藏原值，即使后续请求失败也不遗留。社保/工资保存互相刷新共享 revision，409 不重放。守护 `company-salary.spec.ts`。

## 2026-11-19 WS-06—09 衔接与失败保护

- `parse_cache` / `summary` / `cost_analysis`：缓存的是原始解析，不是同票纠偏或手改后的最终值；在副本上纠偏，元数据、hash 和解析器版本失效后重取。`ParseCache` 保持默认 `DELETE` 日志模式（不产生 `-wal`/`-shm` 伴随文件，避免影响 Windows 损坏隔离 `replace()` 与 `VACUUM`），但改为每 512 笔变更批量提交（`prune()`/`close()` 自动 `flush()`）并对 60 秒内的重复命中跳过 `last_used` 写盘，避免万文件场景在 Windows NTFS 上触发数万次单行刷盘超时。守护 `test_incremental_projections.py` 的万文件差分、等长替换、坏缓存及全量一致性与 `test_cache_governance.py` 批量落盘单测。
- `incremental.rebuild_generation` / `generations`：先完整枚举，再生成普通与成本候选，复核源/人工版本后仅切 manifest，避免页面混读半份新结果。系统路径别名先规范化，兼容旧清单中的别名拼写而拒绝不同根；公司登记与 monitor 配置不能因等价路径混用产生 500。固定导出用回执恢复，未知 Excel 手改不能按旧导出覆盖。守护候选失败、迟到发布、内容损坏和导出恢复测试；读取消费者含工作区草稿，显式旧 CLI CSV 契约保留。
- `company_opening` / `company_settlement`：往来户名必须来自显式辅助期初，不能从无辅助核算的摘要猜测；快照前来源退出余额，未知/覆盖不足不冒零。预付款仍进往来余额，但不能关联付款之后的发票。守护 `test_company_opening.py`、`test_workspace_prototype_ledger.py`。
- `purchase_taxpayer_type` / `CostProjectionService` / `company_inventory`：购入成本取开票月身份，销项率仍取当前保存设置；历史未知不能套当前身份。完整时间线作为依赖，无新票也可刷新到期工作簿。守护历史身份与参考/库存同口径用例。
- `SourceService.put_credential/_revoke_credential`：系统库和 JSON 无共同事务。从候选清理责任切换到旧引用退役的记录，与活动句柄和 revision 共同原子发布，防止失败将来源指向未写入的项。后续显式凭据事务可清理上次遗留项。守护测试见 `test_server_sources.py`。
- `SFTP._password_channel` 与 `askpass.rs`：OpenSSH 会关闭启动时继承的额外 Unix 描述符。通过当前 worker 会话内的一次性本地连接，或 Windows 祖先进程的匿名管道，把密码送给 askpass，再由 OpenSSH 的匿名管道读取。临时私钥由握手退出与父进程取消路径共同清理。守护入口见 `test_sftp_source.py` 与宿主 askpass 测试。
- `source_worker` / `SourceService._run/_commit`：网络 I/O 放可终止子进程，锁只管状态；取消以 epoch 拒绝迟到结果，磁盘发布先于内存指针，失败保留完整快照。守护取消/重启、发布失败和根替换测试；标准 SFTP v3 只能标弱版本，二次枚举不能冒充服务器事务。
- `source_journal.replay` / `source_worker.synchronize_cursor`：先固定授权清单水位、再回放连续页。回执先于下载落盘，只证明事件已收，绝不能用它跳过未随目录与汇总发布的事件。强版本读取只构建截至末游标的候选，后到事件待下轮；旧副本固定，防止失败候选改变正在读的快照。
- `SourceService._write_snapshot/_commit`：目录、已汇总范围与游标只从同一个替换后的 manifest 读取，进度/任务状态不再回写旧版本；权限阻断绑定旧 `manifest_id`，完成一次新核对即可失效。`test_source_change_cursor.py` 针对断档、权限、索引复用、写投影失败及替换前后真实退出进程，`test_server_sources.py` 守护未启用适配器的旧路径。
- `SourceService.company_bindings` 与 `CompanyViewService._invoice_source` 在一次公司请求内固定两侧代际。worker 用选中的源条目关联票头、成本和分类，避免同名文件错误归属。缺少当前绑定对应的代际时暂停消费。定价及预估保存借来源登记锁重核代际，再持本机文件锁提交绑定对应的人工区段。`test_source_bindings.py` 覆盖同内容等价、离线保留、零写回及跨绑定旧预览拒绝。
- `SourceService.preview_content/release_preview` / `file_preview.release_job` / `ServerSourcesPanel`：离线需用户明确同意，租约绑定来源/revision/条目版本；关闭与切换只释放对应来源作业，不放宽本地活动目录权限。无号票使用不透明 entry_id 作为来源家族。守护 server_sources、sftp_source、server-sources.spec.ts 与原 file_preview/API 相邻回归。

- `SourceService.entries` / `ServerSourcesPanel.load`：子树可读计数独立于筛选/分页，只有元信息的文件不能暗示有可读票面；收藏重开先恢复绑定/预算，避免默认值被再次保存覆盖。离线文件及标签入口明确提示副本。守护完整子树计数与 `server-sources.spec.ts` 的元信息、恢复及离线测试。
- `source_worker.summarize` / `SourceService.summary` / `ServerDirectoryPanel`（2026-11-24）：真实 SMB 共享常为多项目混合盘，因此支持按 `parent_id` 仅拉取/解析所选子目录、跳过 macOS `._*` 伴随文件，并在单个非发票 PDF 成本明细失败时保留票头汇总并显式返回 `cost_error`（二次一致性校验亦限定在当前子树，避免无关项目变动打断当前目录）；`selection_summary` 与批量 `previews` 继续严格绑定不透明 `entry_id`、代际与来源租约，不放宽本地 `watch_dir` 权限。守护 `test_server_sources.py` 与 `frontend/tests/server-sources.spec.ts`。

- `DirectoryInvoices.focusTagMenu` / `.tag-menu`：批量选择条位于层级 20，菜单须在其上且在异步标记加载后再次约束窗口边界，否则真实指针会被选择条截获或菜单逃出窄屏；单元测试覆盖边界坐标，浏览器实际点击验证保存。
- `DirectoryInvoices` 的 `.invoice-party__text` 与 `workspace.hiddenInvoiceColumns`：`table-layout: auto` 下直接给 `<td>` 设 `max-width` 易被 `white-space: nowrap` 的固有宽度忽略，单条超长单位名会撑宽整列导致销售方与购买方间出现大段空白，故用 `inline-block` 子元素限宽省略并保留完整文本与 `title`；隐藏列按 `dirKey` 存 `localStorage` 使成本发票隐藏购买方不误影响开具发票，且始终保留至少 1 列防止空表。守护 `frontend/tests/directory-preview.spec.ts`。

## 2026-11-19 WS 后端完整性收尾

- `company_files.DRAFT_WRITE_LOCK` → `company_vouchers` / `company_payroll.save_confirmed`：草稿生成读取同一个申报文件，社保确认的读取 / SHA 核对 / 替换必须共用本进程写入顺序，否则两个请求可用同一 revision 互相覆盖。守护 `test_payroll_confirmation_waits_for_draft_generation_lock`、`test_concurrent_confirmations_cannot_both_replace_one_revision`；不承诺外部编辑器跨进程事务。
- `company_payroll._tax_state/_confirmed_details/_rows_from_body`：JSON 可解析不代表社保月份结构有效；损坏状态不能退为空，脏金额不能变为零计提。`read_relative` / `write_state` 约束目录身份和链接，替换前再看 SHA，保留观察到的外部改动。守护嵌套损坏、非法金额、链接 / 目录替换、混合批次和外部改动测试；Windows 原生竞态另验。
- `company_tax.get`：前期无法产出 closing_credit 时，后续连续假设不能重新成为可计算月份；未解状态与查询范围无关，断档只结束该段、不推定缺月数值。守护 `test_tax_unresolved_carry_blocks_later_months_until_prior_assumptions_are_corrected` 与缺输入 / 断档测试。

## 2026-11-17 P3 保护与原因

- `company_tax`：手工输入是税额，不能推导销售额计税依据；basis.amount 保持 null，税额净额只进入测算和解释。守护 `test_unsigned_taxes_never_present_vat_as_all_tax_total`。

- `company_bank_recognition.recognize_batch`：PDF解析可停留在库内，线程超时不能回收；spawn子进程超时 terminate/join/kill，pending不缓存，刷新续读。守护超时回收、33文件分批、档案/源变化测试。
- `company_bank_layouts.index/save`：先后核对档案与来源身份；保存根身份留在计划上，不能在验证后再依赖可能被并发淘汰的 refs。固定账号与预览哈希绑定，未映射账号列也检查冲突。守护 CAS、缓存失效与 refs 淘汰用例。
- `bank.vouchers.prepare`：有公司版式时拒绝公司根外的银行输入，避免把固定账号带到另一公司；无档案的旧显式输入保持兼容。守护 `test_draft_generation_cannot_apply_company_account_to_external_folder`。
- `workpaper.discover` / `vouchers.prepare` / `company_views._voucher_bank_dir`：三入口共用适配与无链接字节快照，显式公司/目录不靠父目录猜；先全部对账单再回单保证方向；列不全拒绝。守护 CLI、页面、生成与自定义银行目录结果一致。
- `company_voucher_rows.write_rows`：删除首行不能丢业务来源；新增分录不能继承旧数量/槽位/来源链接。含公式/合并表时不猜引用平移。守护证据、其它表保留、错误整批原子拒绝与真实浏览器结构保存。
- `CompanyVouchers.vue`：保存未知不能重发；成功重读才放开，查询失败与迟到响应保持锁定。`WorkspaceModule.vue` 的经典frame只在首次实际访问挂载，避免公司凭证/税费页读取无关活动监控资料；浏览器断言零错误及 frame 数。
- `company_tax.py/company_tax_rules.py`：候选算术不等于已签署适用规则，实时服务只消费候选说明；不把已知VAT小计显示为全部税费。守护独立样例与完整合计始终 needs_review。

## 2026-11-17 P2 保护与原因

- `company_settlement.flow_state`：银行解析错误/缺少完整月份不能证明未匹配；红冲抵销不产生银行匹配。守护 `test_workspace_p2.py` 与 `test_company_settlement.py`。
- `bank/layouts.evaluate`：方向靠每笔余额验证，不靠借贷列名；脏行和多解必须阻断。`statement` 要求显式唯一账号，避免不同账户混入账簿。首行倒推不冒充独立期初校验。守护三种金额/顺逆序、错误余额与 XLSX 零值用例。
- `company_bank_layouts`：计划绑定源字节、映射和 revision，保存时重读；新文件再验证，不能用已确认表头跳过自检。`company_bank` 缓存加档案 SHA 并在读取后重验，避免显示旧方向结果。守护源替换/冲突/复用/破坏用例。
- `company_files`：读取拒绝链接并校验目录句柄身份，原子替换绑定读时根身份；坏状态不覆盖。Windows fallback 只有前后检查，原生 reparse/race 仍需平台验收。守护 parent/leaf/root swap 测试。
- `company_tax`：未签署政策包时只接受显式手工假设，申报/缴纳独立，零需来源。月度正额不跨月冲销，留抵核对不能因查询范围缩短而绕过。守护独立手算、query-independent carry、脏值与状态保护。
- `CompanyTax.vue`：编辑切换税种/月份先读该月及 revision；未知响应查询须比较完整 assumption，不能把另一笔同额记录误认为本次写入。`BankLayouts.vue` 修改映射后禁存直到重校验；`company_bank_layouts.preview` 先跑保存时的 `statement()` 账号检查并返回 `save_blockers`，否则余额链成立却缺账号列的文件会显示可保存、提交后 422。守护 `workspace-p2.spec.ts`、`test_bank_preview_reports_save_blocker_without_account_column`。`WsModal` 传送到 `<body>`，`#app` 前缀的按钮规则不生效，弹窗内主按钮/危险按钮由 `.ws-modal button.*` 同步覆盖。

## 2026-11-17 P1 衔接原因与保护

- `invoice_list._invoice_stats` / `company_views.directory_invoices`：同票家族 Decimal 金额在全部筛选后、分页前计算，避免多格式重复计入及标签合计失真；守护 `test_invoice_tags.py`、`test_company_views.py`、Vue companies 标签测试。
- `company_detection.py`：计划绑定目录身份，创建前校验所有登记输入，持久意图优先于 mkdir 后变化的检测哈希；失败保留已创建目录，登记阶段失败可能已写清单，必须 unknown。守护 `test_api_companies.py`、`workspace-p1.spec.ts`。
- `jierui.export` / `company_export_jobs.py`：预览在任何文件/导出日志/习惯写入前退出；正式执行意图先落盘，未知响应不能重放，防止部分月份已经写出却重复导入。守护 `test_company_vouchers.py`、原导出格式 golden 与 `workspace-p1.spec.ts`。
- `CostProjectionService._outbound_summary`：缓存来源须与公司映射一致，否则目录改映射后会沿用旧全局/旧公司销项；所有入口传递同一来源，当前月有效身份不写回状态。守护 `test_summary_and_costs.py`、`test_company_views.py` 的全部构造点检查和 `workspace-p1.spec.ts` 的只读/回退显示。


## 2026-11-16 工作区明暗协调

| 位置 | 原因 / 不变量 | 守护验证 |
|---|---|---|
| `web/static/skins/website-dark/skin.css` 裸按钮规则 | 外壳的透明 / 选中按钮由变量表达，皮肤裸 `button` 规则会盖出方框并抹掉选中态；`:where` 保持经典页面特异度，后续 `.btn--primary` 仍生效 | 浏览器明暗核对、`test_workspace_frontend.py` |
| `frontend/src/prototype.css` 深色变量 | 浅色原型的墨色填充在深色下会变成近白块；遮罩色须与经典 `.modal-backdrop` 一致，否则外壳与 iframe 出现色差 | 浏览器明暗核对 |
| `workspace-embed.js::reportModal`、`ClassicModuleView.vue::dimmed` | 经典对话框只遮住 iframe；外壳遮罩仅表现层，文档替换 / 隐藏 / 卸载必须清除，避免卡住外壳 | `workspace_embed.test.cjs`、`modules.spec.ts` |
| `OverviewDocuments.vue` 可见后加载 | 每次读取会两次执行银行流水比较；总览打开不应因此变慢，勾稽标签的懒加载保持不变 | `companies.spec.ts` |

## 2026-11-16 项目列与回单保护

| 位置 | 原因 / 不变量 | 守护验证 |
|---|---|---|
| `company_views.py::active_project_fields`、`company_projects.py::project_fields/load` | 分页后附加项目使人工保存立即可见且不改变勾选身份 / 金额；冲突不猜、嵌套损坏拒写 | `test_company_projects.py` |
| `company_receipts.py::_read/create/_validate/page` | 回单独立公司能力，唯一 manifest 源 + HMAC + 文件身份；目录重映射、链接或渲染中变化都不能返回旧票面 | `test_company_receipts.py`、`test_company_settlement.py` |
| `company_bank.py::CachedFolderReader.read/list_files` | 等大小恢复 mtime 的替换及解析中变化不能复用旧字段 | `test_company_receipts.py` 与银行 / 抵扣回归 |
| `CompareGallery.vue`、`CompareThumbnail.vue` | 六项分页限制活跃作业；隐藏停止、迟到响应丢弃，非监控发票不发预览请求 | `compare-gallery.spec.ts`、`companies.spec.ts` |

## 2026-11-14 WS-02 目录身份与 WS-01 隔离策略

- `company_directory_guard.py`：路径名相同不证明目录相同；补建 hash 必须绑定根与现有前缀的设备 / inode，每次 mkdir 之前重验，不使用会穿透被替换父路径的 `parents=True`。缺失子目录的祖先若为文件 / 链接必须阻断。守护：`test_company_directory_guards.py` 的同名替换、根内链接、junction、共享父路径与执行中替换。
- `company_registry.py::_load` 与 `company_setup.py::_load`：JSON 能解析不等于结构有效；目录计划和后续写入会使用嵌套字段，不能把错误映射退回默认值。写前先验证清单，新建登记前重新核对先前目录，避免后续读者得到已经被替换的来源。守护：嵌套清单 / 任务损坏保留与登记前替换测试。
- `api/workspace.py`、`appearance.ts`、`common.js`：用户仅暂停工作区两款皮肤；首次 HTML 和之后的 Vue / 经典缓存读回须遵循同一注入名单，否则刷新会重新加载。隔离只改呈现，不清除偏好 / 资产，独立经典页面继续使用原设置。守护：HTTP、Vue 与 Node 隔离回归；真实默认 / 双平台外观另验。

## 2026-11-14 模块缓存与临时识别（WS-01 第五阶段）

- `App.vue` / `ClassicModuleView.vue`：iframe 脱离 DOM 会丢失浏览上下文，常规切换用附着的 `v-show`；当前刷新才更换 frame key / token，拒绝旧 window / token 返回。隐藏视图不得导航外壳。守护：`modules.spec.ts`、App 缓存 / 批量入库交接与合成浏览器。
- `workspace-embed.js`：六个常驻 SSE 会占满 HTTP/1 连接并阻塞 API；只暂停隐藏 transport，保留原消费者，恢复 onopen 复核。皮肤同步使用代次，旧 GET 不得覆盖较新的恢复入口。守护：`workspace_embed.test.cjs` 的 SSE、来源拒绝、迟到与失败恢复。
- `api/workspace.py`：只对固定页面显式请求加展示适配，原业务控制器与确认 / CAS 保持单一实现；做账使用专用模板也必须包装。守护：`test_workspace_frontend.py` 的七模块嵌入与无关路由拒绝。
- `temporary.ts`：后台运行任务不能挤掉当前历史的来源复核；两者按独立 id 轮询，失效只清空受影响展示。复制也是缓存字段输出，必须在剪贴板写入前再次复核；创建未知不重放。守护：`temporary.spec.ts`，服务端源变更 / 原文件保护相邻回归。
- `TemporaryPreview.vue`：旧页超时只取消它自身的 controller，隐藏 / 切换使旧代次失效并释放 blob；XML 不进入 DOM。守护：临时预览组件用例与实际 PNG 翻页 / XML 验收。

## 2026-11-14 Vue 工作区外观（WS-01 第四阶段）

- `api/app.py::workspace_shell` 共用 `active_skin_link`：只在 Vue 挂载后读取皮肤会令暗色首屏先出现浅色面板；在 head 注入同一份已校验身份与 CSS，并共用恢复判断。守护：`test_workspace_frontend.py` 的三款首屏 / 深链接和恢复不重置保存状态用例。
- `appearance.ts::prepareSkinStylesheet` 与 `AppearanceToggle.vue::toggle`：CSS 预加载时不生效，加载完成才发送保存请求，响应身份一致后替换当前样式；否则资源失败会持久化不可用外观。保存响应丢失只提示核对，不能自动重放；卸载取消待处理样式与请求，迟到结果不能改变页面。守护：`appearance.spec.ts` 的加载 / 超时 / 断线 / 身份不符 / 重复 / 迟到用例。
- `styles.css` 将 Vue 面板和状态色映射到经典皮肤变量；源票面图片保留原色，不用页面整体反色。皮肤的 `overflow-x:hidden` 会形成额外纵向滚动容器，导致长列表时 sticky 模块列 / 侧栏滚出视口；工作区在 html/body 用更高优先级的 `clip` 保留装饰裁剪而不建立滚动容器。切换只换 link 与皮肤身份，不重新挂载业务树。守护：App 未保存公司表单保留测试；1280 / 390 合成浏览器覆盖两款皮肤、勾选与原票面，桌面长列表另核对模块列和侧栏的视口位置。
- `router.ts`、模块列与侧栏返回链接保留 `no_skin`：修复入口若在重定向或导航中丢参数，下一页又会加载损坏皮肤。守护：App 的旧 / 未知路径恢复导航测试；恢复模式组件零请求与 HTTP 保存状态不变契约。

## 2026-11-13 公司选择、新建向导与映射（WS-02）

- 公司 picker 是独立固定用途，返回只填草稿；复用监控用途会混淆“登记公司”与“切换业务来源”。host 拒绝路径等额外元数据，UI 不接收覆盖手工草稿的迟到结果。守护：`test_company_picker_is_a_draft_fixed_capability_with_origin_and_body_guards`、前端 picker 取消 / 重复 / 迟到用例与 Rust payload / ownership 契约。
- 新建先持久化排他执行标记再 mkdir，每步记录意图与观察：断线或重启后“不知道成功”不能变成再次创建 / 登记。部分空目录保留，不做删除回滚；登记原子写成功而事件写失败时必须是 unknown。守护：`test_interrupted_claim_is_query_only_and_corrupt_job_is_preserved`、部分失败与登记事件失败用例。
- setup 共用注册服务的 RLock 与 CAS；规划阶段拒绝与 watch_dir 重叠，因此持锁登记不会触发获取成本投影写锁的纳税人回调，保持原有锁顺序。
- 映射改变会改变公司账簿的事实来源，缓存键不能只有公司 id；但普通对象刷新也不能反复加载。来源变化丢弃旧读请求、选择和未确认目录操作，未保存人工项目归属 / 工资手工值保留。守护：`company-setup.spec.ts` 的映射、选择失效与草稿用例，既有局部更新 / 页面缓存回归。

## 2026-11-13 目录列表与共用原票预览（WS-01 第三阶段）

- 目录预览传完整选择、保留同票各格式，金额家族去重不能复用为预览去重；100 个文件名 / 12 页缩略图是渲染窗口，不是队列上限。守护：`directory-preview.spec.ts` 的多格式与 101 文件用例。
- XML `response.text()` 后再检查读取代际：响应头先到而正文很慢时，光在 fetch 后检查仍会让旧文件正文覆盖新文件。关闭取消读取；持续失效只立即重建一次，避免请求循环。守护：迟到 XML 与持续 410 两项用例。
- 最后一页按钮禁用可能让焦点回到 body；窗口 Esc 监听只处理具有可见布局的面板，关闭时移除监听，避免缓存的隐藏标签响应。浏览器实测发现，组件用例与 PDF 翻页后的浏览器复验守护。
- 日期排序复用后端且在分页前执行；列表与全选只接受当前代际。监控身份变化会使可操作的旧首页身份失效，须重读并清除选择；普通公司对象刷新仍不重载。守护：排序竞态 / 监控切换用例，以及既有只局部更新标签和双击刷新测试。

## 2026-11-11 发票标签（WS-06）

- `company_views.py::directory_invoices` 先复制首页服务返回的 payload 与每一行再附加公司字段和 `tags`：活动目录的行来自首页服务，原地修改会让首页响应带上不属于它的字段。守护：`test_active_directory_hands_over_to_the_live_invoice_list`（断言首页响应没有 `tags`/`tags_error`）。
- 标签定义放本机、标记放公司资料夹：标签的含义是使用者的习惯，标记是对某家公司发票的判断，后者要随资料走。删除定义时逐个公司清除；资料夹离线时读侧忽略未知 id，避免删掉的标签又冒出来。守护：`test_deleting_a_tag_removes_its_marks_everywhere`。
- `CompanyDirectories.vue::toggleTag` 只局部更新该行：重新加载列表会重置页码与滚动，用户对“点一下就抖”敏感。守护：前端用例断言打标签后没有再请求列表。

## 2026-11-11 公司项目汇总（WS-03）

- `company_projects.py::ProjectAssignmentStore`：人工项目归属存在公司资料夹根目录而不是 `runtime/`，资料夹换机器或换人接手时人工判断随资料走；它和 `成本开票状态.json` 一样只在用户保存时写，重新汇总不读写。守护：`test_manual_assignment_is_saved_in_the_company_folder_and_survives`。
- 损坏的 `项目归属.json` 拒绝读写而不是当作空文件：当空文件覆盖会一次丢掉全部人工归属。守护：`test_bad_requests_and_a_damaged_file_are_refused`。
- 一张票备注出现两个项目名称时不择一：选哪个都是猜，列入未归属等人工指定。守护：`test_projects_come_from_remarks_and_manual_values_win`。
- 项目重命名 `aliases` 保持单跳无环（`keys ∩ values == ∅`），并在 `PRICING_LOCK -> _projects._lock` 固定锁序下同步 `服务成本归集.json`：既避免改写源发票或出现多次改名后的循环转发，也防止项目改名后服务收入与人工服务成本脱节或跨锁死锁。守护：`test_project_rename_preview_confirm_alias_collapse_and_service_cost_sync`、`test_damaged_aliases_in_projects_file_are_refused`。
- `build_project_summary` 与 `build_invoice_ledger` 交叉校验：项目页和账簿页对同一批票必须给出同一个合计，否则用户无法判断哪个对。

## 2026-11-11 往来核对（WS-07 第 4 步）

- `company_settlement.py::_party_index`：对账单“备注”列会截断长户名，只认唯一命中的 ≥4 字前缀；命中多家时不归属，因为把付款记到错误的单位比留着待查更难发现。守护：`test_a_name_that_fits_two_parties_is_not_assigned`。
- 组合匹配只接受唯一一组：两组以上发票都能凑成同一金额时任选一组就是猜。守护：`test_more_than_one_set_of_invoices_is_left_unmatched`。
- 红冲抵销先于收付款匹配：否则余额已经为 0，被冲的蓝字票仍显示“未付”，页面自相矛盾。守护：`test_red_letter_invoices_reduce_the_balance_and_unreadable_ones_are_listed`。
- `party_balance` 与 `flow_accounting` 从原始发票、流水清单复算，而不是用往来单位行自己的数：同义反复的校验永远成立，发现不了漏算。守护：上述各用例的 `_ok`。

## 2026-11-13 通用凭证导出配置（BK-01）

- 只替换写文件一步，业务判断仍只在 `jierui.export`：整月拦截、重编号、重复跳过若在每个格式里各写一份，会出现某个格式漏拦的情况。已导出签名不分格式：同一凭证换格式再导一次会被跳过，避免同一凭证进两个账套。守护：`test_an_exported_voucher_is_skipped_in_any_other_format`。
- 捷锐黄金测试对比引入导出配置之前的导出代码的输出（冻结为 `tests/fixtures/jierui_export_golden.json`）：唯一实测过能导入的格式不能因重构改变任何一个单元格。守护：`test_jierui_output_is_unchanged_from_before_the_profiles`。
- 其他软件只标“实验”：各家导入模板是私有格式，只有用友 T3/U8 有公开字段规范，柠檬云表头来自第三方仓库；未实际导入前不能当作可用。按编码引入的格式没有编码时留空，不用名称顶替（会被当作错误编码导入）。
- 校验提示改为“请确认账套里已建档”：同一提醒现在服务所有格式。

## 2026-11-13 工资社保页面（WS-05 第三阶段）

- 只在用户确认后写 `申报数据.json`，且写入的单位 / 个人部分由后端从所确认的险种行求和：草稿计提只读这两个数，页面传来的合计不被信任。守护：`test_confirming_writes_the_month_into_the_tax_file_and_keeps_its_other_keys`、`test_a_confirmed_month_is_accrued_by_the_generated_draft`。
- 整文件按 SHA-256 revision 重写并保留其他键：`申报数据.json` 同时存月度增值税、季度税费、已抵扣进项发票，由人工维护，社保确认不能冲掉它们；文件损坏时拒绝而不是当作空文件。守护：`test_confirming_needs_a_readable_tax_file`。
- PDF 按 token 流识别、每行恰好 11 个数值：文字层可能整行一行或一格一行，按行切会漏读；数值个数不对就跳过，不猜列。守护：`test_reads_the_same_table_from_a_text_pdf` 两种排版。
- 图片不识别：发布包没有 OCR（AGENTS.md 不做本地 OCR 打包版），用户 2026-11-13 决定本轮不支持图片。
- 姓名、证件号默认脱敏返回：页面、截图和诊断默认不出现完整个人信息，只有显式请求时返回原值。

## 2026-11-13 属期文件夹核对与移动文件（WS-05 第二阶段）

- 文件夹名只作提示：期间仍只按内容判定（“5月”文件夹里的空导出不按文件夹名推断所属期的规则不变），否则改名或放错一个文件夹就会改变抵扣与对账结果。守护：`test_check_compares_the_content_period_with_the_folder`（空导出为 unknown）。
- 移动照删除流程：先计划、确认时复核签名，逐文件 fsync 意图后再改名，响应丢失只读日志；移动不能像删除一样从回收站撤回，同名不覆盖、新文件夹只能是 `YYYY-MM`。守护：`test_a_confirmed_move_creates_the_period_folder_and_never_overwrites`、`test_a_file_changed_after_the_plan_is_not_moved`。
- 对账单逐个文件解析：对账单只记录文件名，两个属期文件夹里可能有同名文件，按名字找回会移错文件。
- 与监控目录重叠时拒绝：监控目录内的文件移动会被看作删除 + 新增，手改字段按路径保存，需要走监控自己的流程。

## 2026-11-13 改记入期（WS-05 第二阶段）

- 调整只存在公司资料夹的 `记入期调整.json` 并由 `build_drafts` 应用，而不是改审核表单元格：增值税、库存加权、待认证转出与月度核对都按 `book_month` 计算，只改单元格会让这些结果与凭证不一致；命令行读同一份文件，两边结果相同。守护：`test_rebooking_an_invoice_moves_its_voucher_and_the_cli_follows`。
- 抵扣月份不随记入期改变：能否抵扣是税务事实（开票月、勾选与申报），记入期是账务选择；记入早于可抵扣月份时挂待认证，到可抵扣月转出。
- 范围前开票、记入本草稿的票全部按“已在当月购销中计算”扣出首月期初应有数量（原来只扣补记到首月的进项）：否则调整进来的票数量重复计算。
- 调整文件损坏时生成失败而不是忽略：静默丢掉人工调整会让凭证回到错误的期间。

## 2026-11-13 页面生成草稿与沿用审核（WS-05 第二阶段）

- 页面生成直接走 `prepare` + `write_review_xlsx` + 命令行说明页：两套入口只要有一处不同，页面审核过的表就不是命令行会导出的表。守护：`test_the_page_writes_the_same_workbook_as_the_cli`。
- 沿用审核按来源配对、按导出签名判定：凭证号会因前面增删凭证而变，按号配对会把审核挂到别的凭证上；签名与重复导出判定同一口径，签名不变才说明导出内容没变。银行流水的 row_id 是对账单序号，必须带借方合计复核。守护：`test_regenerating_backs_up_and_carries_unchanged_reviews`。
- 覆盖前先完整备份、现有表读不了就不覆盖：审核表是用户人工审核的成果，重新生成不能静默丢掉。

## 2026-11-13 凭证草稿页面导出（WS-05 第二阶段）

- 页面导出直接调用 `jierui.export`，不另写：整月拦截、按月重新编号、已导出跳过与科目习惯学习都在那里，复制一份就会与命令行漂移。守护：`test_export_writes_the_approved_vouchers_like_the_cli_and_skips_a_repeat`（用导出写出的文件核对凭证号与制单人、第二次跳过、通过但不合格时整月不写）。
- revision 在导出锁内复核：导出写的是用户审核过的那一版，另一处保存或重新生成后必须先刷新。不开放“允许再次导出”：响应丢失后再点只会跳过已导出的，不会重复导入。
- 导出按钮在有未保存改动时禁用：导出读文件，页面上未保存的修改不会进入导入文件。
- 账套“已用到的号”输入框 `v-model` 在 number 输入上给出数字，不能当字符串 `trim()`（前端测试发现）。

## 2026-11-13 凭证草稿的所属期与记账日期（WS-05 第二阶段）

- 移到另一个月的凭证必须重新编号：`read_review_xlsx` 与导出都按“月份 + 凭证号”分组，沿用原号会和目标月的同号凭证合成一张、借贷与审核都会错。号码取目标月已占用号（不含本次移出的）与本次已分配号的最大值 + 1。守护：`test_moving_a_voucher_to_another_month_renumbers_it_and_dates_outside_block_approval`。
- 记账日期不在所属期内仍可保存、但不能审核通过：用户可能分两步改（先改日期再改月份），只在审核时由 `validate` 拦截，与导出口径一致。守护：同上。

## 2026-11-13 比较记录的原票（WS-04）

- `preview` 只附给监控目录、非临时列表的记录，且身份取自该目录当前的首页列表：`preview-jobs` 按当前 watch_dir 重新校验 `invoice_key + source_path`，其它目录的身份是另一份投影的位置，接上去要么被拒、要么指错文件。守护：`test_only_the_monitored_folders_records_open_the_original_invoice`（用附带的身份真实创建预览作业）。
- 图片出错只重建一次：页面渲染失败（不是过期）时无限重建会反复占用渲染与内存上限。守护：`companies.spec.ts` 的 “opens a monitored record's original invoice…”（410 后重建并保留第 2 页、关闭后不再续租）。
- 窄屏 `.grid` 设 `position: relative`：表头里绝对定位的 `.sr-only` 以初始包含块定位，会逃出表格的横向滚动把整页撑宽 60px（浏览器验收发现，勾稽与同号检查标签都受影响）。

## 2026-11-13 同号检查（WS-04）

- 同号不一律判为重复：两家公司一方开具、一方取得的是同一笔交易的两端，标为“双方同一张票”；其余同号才是“疑似重复”，且只给人工核对，不下结论。守护：`test_issued_on_one_side_and_received_on_the_other_is_one_transaction_across_companies`。
- 有勾稽关系的同一公司组合拒绝做同号检查：否则一组本应做进销存 / 往来核对的目录会被降格为号码比对，掩盖勾稽差异。守护：`test_same_number_api_across_folders_and_companies_without_writing`。
- 每边按 `selection_family_key` 合并：与发票账簿、首页勾选同一口径，同一张票的 PDF / OFD / XML 不会自己和自己“同号”。守护：`test_formats_of_one_invoice_count_once_and_shared_numbers_are_listed`。
- `tabId` 只在有第二个对象时追加字段：已有标签 id 保持不变。

## 2026-11-13 多行批量打标签（WS-06）

- 批量菜单打开时从 `GET .../invoice-tags` 读当前标记，而不是用列表行的 `tags`：勾选可能跨页（全选筛选结果），未加载页的标记页面不知道；保存仍是“整张号码的完整标签列表 + revision”，冲突时重新读取，让用户按现状再点一次。守护：`companies.spec.ts` 的 “tags every selected invoice…”。
- 勾选里额外保存发票号码只供批量打标签，传给选择条前剥掉：`selection-summary`、`print-jobs`、`trash-jobs` 的请求体保持 `invoice_key + source_path`。守护：同上（断言合计请求体）。

## 2026-11-13 凭证草稿审核（WS-05 第一阶段）

- 页面直接改命令行生成的审核表，而不是另存一份：`voucher_cli export` 只读这份工作簿，另存会出现两份草稿、导出拿不到页面的修改。守护：`test_edits_write_back_into_the_same_cells_and_unbalanced_vouchers_cannot_be_approved`（用导出自己的 `read_review_xlsx` 读回，并断言其他工作表仍在）。
- 审核通过只在后端用导出的 `jierui.validate` 判定，任一不过整批不写：页面的实时借贷合计只是显示，另写一份校验会与导出口径漂移；部分保存会让页面与文件不一致。守护：同上与 `test_voucher_draft_api_lists_reads_and_reports_blockers`（`error.details` 逐张原因）。
- 改过的已通过凭证清空审核：否则改了分录仍带旧“通过”被导出。保存带文件 SHA-256：命令行重新生成或别处改过后，旧页面不能覆盖。守护：`test_editing_an_approved_voucher_needs_a_new_review_and_stale_saves_are_refused`。
- 改科目编码时同步或清空表内科目名称：打开工作簿的人看到的名称不能与编码不符。金额以 Decimal 写回，与生成命令一致。守护：`test_an_edited_code_refreshes_the_sheet_name_and_malformed_saves_are_refused`。

## 2026-11-13 目录标签的勾选操作条（WS-01 第二阶段）

- 勾选合计不在 Vue 里算：同票家族去重与三项金额的冲突 / 缺失规则只在后端 `selection-summary`，前端再写一份就是两套口径。守护：`companies.spec.ts` 的 “selects invoices on the monitored folder…”（断言请求体只含 `invoice_key + source_path`）。
- 删除确认的响应丢失时只读执行日志：重新确认可能重复移动文件。删除结果放在列表而不是操作条里：完成后清空勾选会卸载操作条，部分完成的逐文件结果不能随之消失。守护：同上（确认只发一次、随后 GET 日志、结果面板仍在）。
- `DirectorySelectionBar` 的删除计划 `trash` 必须在立即执行的 `watch` 之前声明：否则组件一挂载就抛错。

## 2026-11-11 比较明细与并排原始记录（WS-04）

- 计算过程 `steps` 在后端用 `cost_of_sales` 实际用到的数值生成（销售成本写成“金额 × 数量 ÷ 可售数量”而不是“数量 × 舍入单价”）：前端拼式子会因舍入与真实结果差几分，等于另写一份算法。守护：`test_categories_point_at_their_invoices_and_explain_the_month`。
- 类目与并排记录共用后端 id，前端只过滤：类目归属（品类、往来单位、所属期）是后端判断，页面按名称或金额去猜会与核对结果不一致。守护：`test_parties_and_matches_point_at_their_rows_side_by_side`、抵扣用例的 `record_ids` 断言、`companies.spec.ts` 的 “opens a category's calculation…”。

## 2026-11-11 工作区外框（WS-01）

- 首页标签用 `v-show` 常驻、以 `id#refresh` 为 key：关闭才丢缓存，双击 `hi.` 只让当前标签的 `refresh` 加一而重建，其他标签不受影响。守护：`app.spec.ts` 的 “opens sidebar nodes as tabs once…” 与 “refreshes only the active tab…”。
- `DirectoryPanel` / `DirectoryInvoices` 的 `watch` 用 `公司 id/目录键` 字符串：公司清单刷新会换成新的 company 对象，返回数组的 getter 每次都“变化”，会让列表无故重载。守护：“refreshes only the active tab…”（隐藏的公司标签不重读）。
- 首次进入只自动打开一次监控中的公司（`seeded`）：用户全部关闭后停在起始页，刷新公司清单不得把标签重新打开。守护：同上第一条。
- 侧栏的比较组合只来自 `relations.ts`（与后端 `COMPARE_RELATIONS` 相同的四组），前端不计算任何结果；不同公司或无勾稽关系时禁用并说明，后端仍会拒绝。守护：“compares two folders of one company…”。

## 2026-11-11 进销存（WS-07 第 4 步）

- `company_inventory.py` 调用 `bank.vouchers.cost_of_sales`，不另写加权平均：页面上的销售成本必须与做账草稿的结转同一算法，两处结果才能互相核对。守护：`test_month_end_weighted_average_rolls_stock_forward_and_merges_names`。
- 逐月从最早月份滚到最晚月份（包括没有发票的月份），`start/end` 只筛选显示：从范围首月重新按 0 起算会丢掉之前的结存。守护：`test_range_starts_from_the_rolled_forward_stock`。
- 库存按品类（`goods_family` + 单位）而不是规格计算：账套库存商品按品类设明细，只有同一粒度，账套读回的期初才能落到对应的行；规格行只细分购销，不分摊期初与成本，否则规格成本之和会因舍入与品类不符。守护：`test_specs_are_a_breakdown_of_the_category_row`、`test_opening_comes_from_the_book_readback_per_category`。
- 账套期初只在读回包含期初月份之前的月份时采用，并把这些月份的发票移出滚动：账套余额已经包含它们，再计一次就重复；读回不足时按 0 起算并写明原因，不拿半截读回当期初。没有单位的分录不猜单位。守护：`test_book_readback_without_earlier_months_keeps_the_zero_opening`、`test_unit_less_book_line_is_not_guessed_onto_one_of_several_units`、`test_broken_or_incomplete_books_never_stop_the_check`。
- `projections/costs.py::read_only_inputs`：比较的两个目录多半不是监控目录，`snapshot` 会刷新 schema、重写工作簿，读取就会改动用户目录。守护：`test_compare_api_reads_both_projections_without_writing`（前后文件 mtime 不变）。
- `_qty`：`cost_of_sales` 的零值带两位小数，数量直接 `str` 会变成“5.00 吨”；数量要保留自己的精度（2.345 吨），不能按金额格式化。
- `CompanyInventoryResult.vue` 的逐月明细放在品目下方整行展开：嵌在“说明”格里的子表在窄屏会被截断。
- 2026-11-17 `bank.vouchers.purchase_family_treatment`：进销存与做账草稿共用同一判断，燃油、无库存明细的电梯不进库存品类而列入 excluded；只靠提示会让期末库存虚增（BUG-05）。销项同一品类也排除，否则会变成“进项中找不到”的假卖超。守护：`test_goods_booked_outside_stock_are_listed_not_counted`。
- 2026-11-17 `read_book_inputs` 取最新 `科目表_*.json` 快照：账套建账后新增的库存科目只在读回快照里，读 `凭证/科目表.json` 会让 `account_code` 为空、电梯被误判为固定资产。没有序时账也读科目表。守护：`test_newest_books_snapshot_names_the_accounts_and_keeps_project_elevators_in_stock`。
- 2026-11-17 `company_vouchers._books(root, name)` 用该草稿生成时的科目表（`草稿生成参数.json` 的 `ledger`，命令行生成的表按最新快照）：审核、保存、导出与生成必须是同一份科目，否则新科目在页面上不可用、旧科目在导出时才报错；记录的快照不在时拒绝审核，不换用别的科目表。守护：`test_review_checks_codes_against_the_chart_the_draft_was_generated_with`。

## 2026-11-11 抵扣核对（WS-07 第 4 步）

- `company_deduction.py::parse_deduction_workbook`：部分清单的 dimension 只有 A1 或小于实际范围。先重置只读范围，避免截掉属期或合计行。守护：`test_deduction_uses_physical_rows_despite_short_dimension`。当期没有勾选时，电子税务局只导出一格“发票清单”，文件里没有所属期。按文件夹名（“5月”）推断会把用户随手起的名字当成事实，所以只报告为“空清单、所属期未知”。守护：`test_empty_and_unrecognised_files_are_reported_not_guessed`。
- `_amount`：清单金额是 Excel 浮点数，必须经 `str()` 的最短表示再到 Decimal，直接 `Decimal(float)` 会带出二进制尾数，合计行核对会差几厘。守护：`test_parser_reads_period_rows_and_total`。
- `read_deduction_lists` 按相对路径命名：每月导出都叫 `用途确认信息.xlsx`，只给文件名时用户分不清是哪个月。守护：同上空清单用例断言 `5月/用途确认信息.xlsx`。
- `build_deduction_check` 的“目录有、清单无”只列专票，并给出所属期不早于开票月的已有清单：有这样的清单说明“该勾未勾”，没有则只是“还没有清单”，两者不能混为一谈；普票不能抵扣，只计数。守护：`test_lists_and_invoices_are_matched_by_number_and_period`。
- `company_views.py::COMPARE_RELATIONS`：算法由两类资料的关系决定，不由请求决定；没有勾稽关系的组合直接拒绝，避免页面给出拼凑的关联。守护：`test_compare_api_refuses_unrelated_pairs_and_bad_months`。

## 2026-11-11 公司账簿的银行流水（WS-07 第 3 步银行部分）

- `company_bank.py::BankFlowReader.read`：目录列不全（超过 2,000 个 PDF 或 2 秒）时整体拒绝汇总。只汇总列出来的那部分，会让缺掉的月份看起来像“没有收支”。守护：`list_bank_pdfs` 的完整性返回与 `test_receipts_are_recognised_but_not_parsed`。
- `_bucket`：没有对账单的月份不给余额（`null`），任一缺月让该期校验不成立。用 0 或上月期末补齐会让缺月与“当月无交易”无法区分，守恒校验也会被凑平。守护：`test_a_month_without_a_statement_is_missing_not_zero`、`test_a_quarter_with_a_missing_month_fails_even_when_the_ends_exist`。
- `company_views.py::_bank_ledger` 与发票账簿并列返回、`checks_ok` 分开：银行口径（收付款）和票面口径不能互相抵消；银行目录读不了也不能挡住发票汇总。守护：`test_ledger_api_adds_bank_flows_beside_the_invoice_ledger`。
- `bank/workpaper.py::discover(parse_receipts=False)`：账簿只需要余额链，回单逐页按坐标解析很慢；版式改为只看首页识别，对账单才读全部页面。CLI 默认仍解析回单。守护：`test_reader_reuses_the_parse_until_a_file_changes`（断言调用参数）与 `tests/test_bank_workpaper.py`。

## 2026-11-10 工作区“公司”模块（WS-02 / WS-07 界面）

- `frontend/src/api/client.ts::acceptPartial`：子目录补建部分失败时后端返回 `ok:false` 但带逐项 `created/skipped/failed`；默认把 `ok:false` 当错误会丢掉这些结果，用户就不知道哪些文件夹已经建好。守护：`companies.spec.ts` 补建用例。
- `stores/companies.ts::write`：版本冲突时先重新读取清单再抛出提示，不自动重放写入，避免覆盖另一个页面刚做的修改。守护：`reloads the list after a revision conflict instead of overwriting`。
- `CompanySettings.vue` 只在 `company.id` 变化时重置：切换监控目录、补建子目录都会刷新清单，若按对象变化重置，会冲掉用户正在编辑的纳税人身份。
- `CompanyLedger.vue` 的 `<details :open="!checks_ok">`：校验全部成立时收起以免占屏，任一不成立必须展开标红，不能让失败藏在折叠里。守护：`shows failing conservation checks in red`。

## 2026-11-10 公司发票账簿（WS-07 第 3 步发票部分）

- `company_ledger.py::_family_amounts`：三项金额必须同时识别并守恒才计入，否则整张列入 `excluded`。按字段分别累计（首页勾选合计的做法）会让三列合计来自不同的票集合，账簿里“不含税 + 税额 = 价税合计”就不再成立。守护：`test_formats_of_one_invoice_count_once_and_broken_ones_are_listed_not_counted`。
- `_ZERO_TAX_RATE`：免税判断只认整串为 0 或 0%，不能用子串，否则“10%”会被当成零税率，把缺失的税额补成 0。守护：同上用例中的 10% 行。
- `build_invoice_ledger` 先判期间范围再判金额：范围外的票不应出现在“不计入”清单里；日期未识别的票在有范围时不进合计，因为无法证明它属于该期间。守护：`test_periods_ranges_and_undated_invoices`。
- 不按公司名称剔除发票：登记名称与票面全称常不一致，自动剔除会静默丢票；改为提示购买方/销售方不一致。守护：`test_party_and_cross_listing_warnings`。

## 2026-11-10 按公司只读目录与纳税人类型（WS-07 第 2 步）

- `targets/companies.py`：查找放在 `targets/` 而不是 `services/`，因为 monitor daemon 与 spawn 子进程不经过 AppState，`monitoring/` 也不能依赖 `services/`；坏清单读作“无公司”，成本页与同步照常工作，损坏由清单 API 报告。守护：`test_company_taxpayer_lookup_follows_folder_and_month`。
- `background_sync.py::_run_background_sync_process(company_taxpayer=…)`：子进程没有 AppConfig，由父进程查好后传入；daemon 是长驻进程，按每次同步现查以跟随清单修改与跨月。守护：`test_every_cost_projection_and_synchronizer_receives_the_registry_lookup`。
- `cost_analysis.py::build_cost_analysis_outputs` 在解析后、写工作簿前才调用 `company_taxpayer()`：长时间同步期间改了清单，不会被同步开始时读到的旧值覆盖；`services/costs.py::refresh_workbook_tax_profile` 因此在写锁被占用时可以直接返回 `sync_running`。
- `CostProjectionService.read_fingerprint` 含有效类型：类型变化不改任何投影文件，不纳入就会让分页读缓存继续返回旧价格。守护：`test_registry_taxpayer_type_prices_the_reference_and_keeps_the_saved_rate`。
- `effective_tax_profile` 只换类型、不换税率：清单不替用户在 3% 与 1% 之间选择，小规模配非常用税率时由既有 `warning` 提示。`save_reference_status` 拒绝与清单不同的类型，避免页面保存后又被清单覆盖、看起来“保存无效”。
- `company_registry.py::_after_write` 在释放 AppState 锁后才回调成本刷新，并且只比较纳税人类型（改名不重写工作簿）：刷新要取投影写锁，持有 AppState 锁去等它会阻塞其它请求。守护：`test_registry_edit_reprices_the_active_company_and_rewrites_the_workbook`。
- `company_views.py::_read_processed/_scan_signatures` 不用 `MonitorState`：它的构造函数会建目录，`load_processed` 遇坏文件会备份并重写；非活动目录必须完全只读。扫描有 20,000 项 / 2 秒上限，未扫完时删除数不计、无差异只能判 `unknown`。守护：`test_directory_views_report_projection_and_freshness_without_writing`、`test_missing_processed_record_reads_as_unknown`。

## 2026-11-17 工作区 P1 对接修正

- `company_export_jobs.py::_REJECTED_BEFORE_WRITE`：只有 `export_draft` 在调用 `export()` 前自查抛出的错误码记 `rejected`，页面据此放开按钮；`VOUCHER_DRAFT_UNREADABLE` 包住 `export()` 本身，可能已写一半，必须保持 `unknown` 只查询。两种状态下同 token 都不重放。守护：`test_export_pre_write_refusal_records_rejected_receipt`、`test_export_mid_write_error_stays_unknown`。
- `company_detection.py::register` 的 `failed` 分支：`failed` 只在写公司清单之前记录，同一计划可再执行；旧记录改名保留，不覆盖。守护：`test_failed_registration_before_registry_write_can_run_again`。
- `services/costs.py::cost_view` 临时快照与 `page-costs.js::costSyncCount`：首次构建 / 空快照没有完整投影，待核对与未解析明细数未知，后端发 null，页面显示“待统计”；只有非负整数才显示为张数，避免把未知写成 0 或 undefined（BUG-03）。守护：`test_failed_cost_build_never_promotes_partial_rows_to_editable` 与 Node 用例 “cost sync banner shows unknown counts…”。
- `scripts/dev/workspace_p3_e2e.mjs` 的就绪探测走浏览器：本机 Agent 沙箱拦截 Node 进程连接回环端口（CDP 端口除外），而浏览器能访问夹具；CDP 模式只关闭自建 context，不关外部浏览器。
- `page-costs.js::renderTaxProfile`：工作区内只锁纳税人身份（以公司清单为准），销项税率保持可改，依据用户 2026-11-10 的决定；后端 `save_reference_status` 拒绝与公司身份不一致的类型。守护：`workspace-p1.spec.ts` 的 B6 用例。

## 2026-11-10 公司清单（WS-07 第 1 步）

- `company_registry.py::CompanyRegistryService._load/_corrupt`：损坏、未来版本或缺字段的清单不回退为空，否则下一次保存会抹掉全部公司；保留原文件并拒写。守护：`test_corrupt_registry_is_kept_and_blocks_writes`。
- `_clean_root`：根目录按解析后、大小写折叠的路径比较，禁止重复与嵌套，后续公司聚合才不会把同一文件计入两家公司；`_clean_subdirs` 同理禁止六类子目录相同或嵌套。守护：`test_names_are_unique_and_roots_cannot_repeat_or_nest`、`test_subdir_mapping_must_stay_inside_the_root_and_be_distinct`。
- `detect_subdirs`：同一文件夹命中多类提示词时不归入任何一类，改为提示创建标准目录，避免把抵扣清单当成开具发票读。守护：`test_create_detects_existing_folders_and_never_guesses_ambiguous_ones`。
- `_subdir_status`：`resolve()` 也会跟随已存在前缀里的链接，因此“父目录是指向外部的链接”的缺失子目录在创建前就被拒绝。守护：`test_linked_parent_that_leaves_the_root_is_blocked`。
- `_plan/create_subdirs`：`plan_hash` 绑定清单 revision 与每项路径/动作，确认时在锁内重算；`mkdir(exist_ok=False)` 在预览后出现同名项时不覆盖。守护：`test_subdir_creation_is_preview_then_confirm_and_only_makes_empty_folders`。
- `clean_taxpayer_periods/taxpayer_type_for`：空即未设置，不默认一般纳税人（税务规则“未知不为零”）。守护：`test_taxpayer_type_follows_effective_month`。

## 2026-11-09 工程门禁、路由拆分与 Vue 前端

- `api/app.py::create_app` 的 `include_router` 顺序：每个路由组放在其路由原来注册的位置，FastAPI 0.141 以 `_IncludedRouter` 按序惰性匹配，故重叠路径（发票详情与 trash-jobs、皮肤 `{skin_id}` 与固定动作）的命中顺序不变。守护：拆分时 OpenAPI 逐字节一致、792 个方法×路径样本命中同一端点，以及 `test_api_contract.py`。
- `frontend/vite.config.ts::versionQuery`：构建产物提交在 `web/` 内，固定文件名让发布白名单、Core Build ID 文件集合与 FILE_MAP 不随每次构建漂移；缓存刷新改由 `?v=` 内容哈希承担，与旧页面同一缓存规则。守护：`test_workspace_frontend.py` 与 CI 的构建可复现检查。
- `requirements/lint-tools-py314.lock` 独立于 `test-tools-py314.lock`：后者由 Windows 重打包配置引用，改动会牵动发布核对；lint 工具不进入任何成品。
- `.github/workflows/ci.yml` 的 Windows clippy 已在 2026-11-24（ENG-01）对 `host_rpc.rs` 仅 macOS 重启路径符号加 `#[cfg(target_os = "macos")]` 后切换为 `-D warnings` 阻断；Windows updater 2.10.1 经 `on_before_exit` 直接退出并拉起安装器，不走 `request_relaunch`。
- `projections/costs.py::save_reference_status` 已在 2026-11-24（ENG-02）改为合并工作簿独有的非默认已开/加价率状态与既有行空白字段并移除 `noqa`，避免保存一行时重写工作簿而抹掉仅存于工作簿的其他行状态。守护：`test_save_reference_status_preserves_workbook_only_status_for_untouched_rows`。
- `src-tauri/src/backend.rs::resolve_port_conflict_with`（ENG-10）：用户确认关闭旧 InvoiceHub 对话框耗时不可控，确认后必须先重检端口并再次比对 `pid/product_version/runtime_dir`，防止旧进程中途退出后被非 InvoiceHub 服务接替端口而误发 shutdown；`--no-startup-dialog` 始终拒绝自动关闭。守护：`port_conflict_state_machine_guards_unknown_decline_and_toctou_changes`、`loopback_port_conflict_recovery_shuts_down_confirmed_invoicehub_and_rejects_unknown`、`test_tauri_fixed_port_conflict_recovery_requires_confirmation_and_revalidation`。
- `storage/generations.py::prune_generations` / `storage/source_cache.py::evict_objects`（ENG-09）：回收代际/汇总前先改名为 `.pruning-*` 墓碑再递归删除以保证崩溃可续接，且严格保护当前 manifest、回执引用代际、进程内 `pin_generation` 读者与活动预览租约对象，损坏 manifest 直接跳过不删任何代际。守护：`tests/test_cache_governance.py`。
- `extraction/ocr_client.py::extract_validated_invoice_fields` & `services/ocr.py`（OCR-01）：对图像 OCR 文本以虚拟 `.pdf` 后缀调用 `_record_from_text` 复用完整三元组/锚点校验并二次核验号码位数/税率/算术守恒；Access Token 仅落 `runtime/.ocr-secrets.json`（`0o600`），不进 `app.local.json` 或 API 返回。守护：`tests/test_ocr_paddle.py`。
- `bank/export_profiles.py` & `services/company_vouchers.py::_export_profile`（BK-01）：工作区 API 与 Vue 页面默认切换为软件无关的 `generic`（通用凭证表，支持 `read_generic_entries` 无损读回），显式选择 `jierui` 或旧 CLI 不传 `--profile` 仍保持既有黄金模板逐单元格一致。守护：`tests/test_export_profiles.py`。
- `api/main.py` 在设置 `INVOICE_HUB_ROOT/CONFIG` 后才调用 `create_app()`，`api/app.py` 不再有模块级实例：旧实例让任何导入都按仓库默认配置做启动同步，测试会改写 checkout 的 `runtime/` 与 `发票文件/`（ENG-07）。守护：`test_importing_the_api_module_builds_no_app_state`、`test_cli_creates_exactly_one_app_state` 与 `tests/conftest.py` 的仓库状态快照。
- `host_rpc.rs` 测试的 `accept_within`：阻塞 `accept()` 在发送线程无法连接时会让整个测试二进制挂起，改为有时限失败。

## 2026-10-09 双平台构建保护

- `trash.py::post_delete`：Microsoft明确规定PostDeleteItem的psiNewlyCreated表示回收站中目标，NULL不能证实可恢复；在前置veto后仍验证结果。守护：COM成功/失败/取消/缺少目标测试。依据：[Microsoft PostDeleteItem](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nf-shobjidl_core-ifileoperationprogresssink-postdeleteitem)。
- `lib.rs::accepts_temporary_file_drop`：详情返回token只影响首页状态；按固定origin与路径而非整个URL字符串判断，避免返回后拖入失效，保持其它页面和远端拒绝。Rust正反例守护。
- `generate_desktop_icon.py`：固定hi.拉丁字标原稿采用BASIC布局，可选Raqm不能使跨平台重生成像素漂移；原master逐像素回归保持。
- `build_manifest.py::_is_build_cache`：editable安装元数据不进入任何core包，不参与core身份；真实源码仍逐文件纳入。身份测试覆盖元数据无影响与源码变化会改变指纹。

Windows验包测试中的假凭据在运行时拼接：保持生成文件的扫描正反例，同时源码归档不携带凭据形状字面量；不降低 `content_scan` 的识别规则。守护为 `test_tauri_windows_portable_verifier_uses_dependency_scope_for_locked_cpython_lib` 与整份源码归档扫描。

## 2026-10-09 勾选工作流保护

| 判断位置 | 原因与不变量 | 守护测试 |
|---|---|---|
| `platform/trash.py::recycle_guard` / `_windows_trash` | 请求回收仍可能遇到磁盘不支持；PreDeleteItem必须阻止永久删除，COM对象及回调活到释放完毕 | `test_windows_guard_vetoes_permanent_delete`、`test_windows_com_contract_fails_closed` |
| `invoice_trash.py::commit/_record_file` | 原生操作前持久化意图，结果不明只能查询，不能删除同名替换文件；逐项追加避免平方级写入 | `test_trash_confirmation_exact_selection_and_idempotence`、`test_interrupted_journal_is_observed_without_retry` |
| `AppState.commit_invoice_trash` | 活动目录、monitor写入与确认来源串行；忙锁不等待解析，变动只经既有同步更新投影和保留手改 | `test_confirmation_revalidates_all_before_any_move`、`test_stale_cross_origin_symlink_and_busy_rejected` |
| `selection_cost_breakdown` | 金额行去重与来源集合分开，确保来源只归属于该项目/税率 | `test_provenance_tracks_project_tax_and_keeps_money_deduplication` |
| `page-index.js::loadFilePreviewJob/confirmInvoiceTrash` | 全量选择只作导航，当前项按需准备；删除响应丢失只能GET日志，不重发POST | `tests/selection_workflow.test.cjs` |

平台接口依据：[Apple FileManager Trash](https://developer.apple.com/documentation/foundation/filemanager/trashitem(at:resultingitemurl:))、[Microsoft PreDeleteItem](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nf-shobjidl_core-ifileoperationprogresssink-predeleteitem)。


## 2026-10-09 临时识别的来源与异步边界

- `TemporaryRecognitionService.preview/_preview_source`：仅选择授权或历史 item 可访问 watch_dir 外文件；返回缓存前后核验整线程，防止预览绕过源失效限制。守护：历史重启、跨线程 id、同元数据改内容、渲染中删除、缓存回收回归。
- `temporary-recognition.js` 的预览代际/序号：切换文件、页码或离开后，迟到内容及校验失败不得清除新视图；XML 仅 textContent，blob URL 在离开时释放。守护：Node 迟到响应、源失效清空、纯文本与返回测试。

- `TemporaryRecognitionService._public/get`：历史不是源文件备份，任一来源失效必须省略全部 items；守护：删除、移动、替换和相同元数据下内容变化测试。
- `recognize_job`：只处理显式选中的来源，进度写 runtime 缓存，禁止扫描所在文件夹或进入正式投影；守护：排序、逐份发布和原文件不变测试。
- `temporary-recognition.js`：generation 拒绝迟到 picker/历史结果；网络失败先隐藏旧表格，复制前再次核验来源；守护：Node 异步竞态回归。
- `main.rs`：只有固定 origin 首页消费原生拖入路径，私有 RPC token 不进入事件；多选复用固定枚举、原生线程调度和120秒预算。


## 2026-10-09 渐进读取保护

| 位置 | 原因与不变量 | 守护验证 |
|---|---|---|
| `ReadViews.read/save_cost` | 同一次读事务绑定页数据与代际；成本四表同事务发布，防止复制跨代际混合 | progressive loading 的分页/过期 revision 回归 |
| `CostService.cost_view`/ `MonitorState.try_sync_write_lock` | 非阻塞读缓存不能取消原投影互斥；锁释放不代表生成成功，失败临时明细永远只读 | 写锁占用时可读、失败后不可编辑 |
| `InvoiceListService.list_invoices`（`services/invoice_list.py`）/ summary 解析循环 | 临时列表在家族校正前可见但不能用于选择、详情、打印和导出；完整结果仍用原位置身份校验 | 暂停第二张解析、分页全量统计及既有选择身份回归 |
| `DocumentIndex.build_index` / `document_state` | 入库准备与出库解析分阶段；首页勾选已给出票的身份，无需触发无关出库扫描 | selection_only 无扫描、进程停止/恢复与候选预览回归 |
| `document_outbound_preview` | 元数据复用仅节省紧随预览的文件状态读取；源文件变化或导出仍需验证 | 状态不重复解析、源文件中途变化拒绝、临时预览导出拒绝 |

## 通用检查点的恢复与私有边界

`agent_handoff.py::Store.save` 先提交 journal 再更新投影，避免多文件中断导致已确认进度丢失；expected revision 与 私有根目录锁防旧执行者覆盖新记录。`build_agent_handoff.py::package` 仅复制公开白名单及固定 runtime，不能递归复制工作目录。对应工具/打包回归覆盖中断、并发、未知结果和私有成员拒绝；actor 是协作标签，不是系统安全边界。跨 project 可用性扫描与写入必须共用私有根目录锁；仅共享扫描而各自加 project 锁仍会发生双认领。Git 采集清除调用环境中的工作区/索引覆盖变量，避免把另一任务的 Git 身份当成本目录真值。

1.1 的 `brief` 明确省略字段与行动前展开标记，防止为了省 token 隐去约束或未知结果；默认 resume 不调用 snapshot，claim 只复核一次。`Store.save` 先比较去除时间/revision 的内容，无变化零提交；增量事件可重建全文，更新一个任务不能改写其它 CURRENT。`resolve_reference` 只查本地明确绑定，多个匹配直接拒绝，不读取聊天或按时间选任务。守护测试覆盖摘要预算/全文保留、无变化无写入、只读不哈希、引用歧义、v1→v2追加和坏delta恢复拒绝。

功能约束按需读取：规则正文维护在 `rules/`，本页维护原因、不变量与守护测试的对应关系。先按 [任务快速索引](AGENT_TASK_MAP.md#quick-lookup) 定位全部命中项，再读取规则全文及对应实现章节；AGENTS.md 保留全局必读规则。

## Agent 入口与功能规则分层

| 维护位置 | 原因与不变量 | 守护 |
|---|---|---|
| AGENTS.md / CLAUDE.md → 任务快速索引 → rules 专题 → 原有任务行 | 新任务没有前一段聊天上下文；全局规则必须完整可读，功能规则必须能从问题定位且不因迁移降级为可选。正文只在所属专题维护，避免两个 Agent 入口各自复制失效细则 | `test_agent_entries_and_scoped_rules_remain_navigable` 锁定入口 16 KiB / 4 KiB 预算、双向规则链接和唯一锚点；原有文档契约继续覆盖文件地图、正文约束、无本机路径、链接与围栏 |

[收尾检查](AGENT_TASK_MAP.md#task-closeout)比较首次快照和当前文件。只看 Git 的修改标记会误用上一轮写过的日志，只看最后一次检查点又会漏掉本轮早期改动。单凭文件名不能判定行为是否发布或验收通过，检查工具只报告缺失和复核提示。`test_development_documentation.py` 用合成快照保护这一边界。

## 税务工作台拟议不变量（2026-09-11）

这里登记[设计](../TAX_WORKBENCH_DESIGN.md)与[政策来源治理](../TAX_POLICY_SOURCES_AND_REVIEW.md)的后续注释位置，不宣称对应生产源码或守护测试已经存在。

| 拟议交接点 | 为什么必须说明 | 未来守护 |
|---|---|---|
| 公司绑定 → 只读归集 | `watch_dir` 导航不是独立税务公司授权，默认空不得偷读父目录 | 空绑定零 IO、跨公司/越界拒绝、旧任务迟到 |
| 原生选择器 → 设置草稿 → 检测/保存 | 复用原生面板但使用独立公司用途，选择不能隐式保存/切换监控目录；取消和迟到返回不得覆盖新草稿 | 双平台原生选择、取消/失败/超时/重复拉起、设置关闭后返回与保存前隔离 |
| 入口偏好 → 单一图标 / 弹窗 | 缩小可见图标仍保留点击范围；置顶入口在首页左侧独立工具槽居中，不打断模块顺序；移动入口不应重建计算器状态；拖动与打开必须区分 | 位置切换保留草稿、入口唯一、拖动后不误开、视口变化与重置、保存失败恢复 |
| 卡片布局 / 自定义税率 → 正面按键 / 待重算 | 长解释和新增输入行不能挤走按键；自定义是输入假设，不能沿用旧官方结果 | 短窗口 20 键、长背面/结果滚动、税率编辑不增高、范围/精度与旧结果失效 |
| 事实快照 → 税务引擎 | 发票、抵扣、义务、记账和缴款期间不同，未知不是零 | 跨月抵扣、红字、多格式、缺期初与单月/季度反例 |
| 引擎 → 正面/翻面 | 用户数字与解释必须属于相同 run、规则和快照，前端不重复计算 | trace 数值与模板同源、结果 stale 时解释失效 |
| 规则选择 → 优惠 | 小规模、微利资格、六税两费和教育免征不是同一开关；2026 临界比较符不同 | 起征点前/等于/后、身份负向、舍入节点复核 |
| 并列选择 → 小计 | 票面额/累计额/已缴额和附加父子项目不能重复求和 | 叶子 ID、量纲/期间、缺资料/旧结果排除 |
| 政策来源 → 规则包 | 视频号与自媒体没有文号、条款定位和有效期，无法在解释中引用也无法判定失效；解释性材料一旦被当成法条，错误会随规则包扩散 | A/B/C/D 分级、线索回溯到官方原文、规则包只含 A 级来源与签署记录 |
| 规则包 → 申报表映射 | 表式随政策版本调整，过期映射比没有映射更危险：用户会照着旧行次填报 | 表式版本变化后映射 stale、缺表式样例时不输出行次 |
| 规则包 → 征期与期限提醒 | 期限只作提醒，不构成已申报证据；推断出的日期会被当成事实 | 记录来源与核对日期、未核验显示“未核验”、税费种认定优先于通用日历 |
| 结论 → 留存备查清单 | 多数优惠是自行判别、申报享受、资料留存备查，算得对但拿不出资料仍是风险 | 清单来自本次实际引用的规则与证据、资格类型可指认证据文件 |
| 资格与认定 → 历史属期 | 纳税人身份、资格和税费种认定会变；用今天的身份算以前的属期是最隐蔽的错算 | 带生效期间的状态回放、跨期递推例、政策变更例 |

合成原型的入口注释与固定小计注释明确其无税务算法/业务 IO 边界；源码语法和交互核对只能验证设计表现，不能冒充生产算法与成品验收。

2026-09-09 `tauri_windows_portable.py::_replace_staging` 对 Windows 5/32/33 最多重试 20 次、累计 1.9 秒，处理新复制 EXE/DLL 后目录发布的短暂占用；持续拒绝与无关错误仍停止，不复制半成品或放宽清单。`test_stage_publish_retries_only_bounded_windows_sharing_errors` 守护成功、次数上限和错误范围。

2026-09-09 `BackendHost::launch` 清除 PYTHONHOME，避免用户 Python/Conda 的标准库路径使随包解释器在 encodings 初始化时退出；spawn 前重置诊断、只输出 OS 错误码，避免旧握手记录和敏感环境值进入新诊断。Windows 随包 Python 污染/清理实验及新包启动验收守护；`windows_abortive_close_preserves_framing_and_reports_truncation` 使用真实 Winsock SO_LINGER 验证完整 200/204 与截断 10054 的区别。

## 参考凭证草稿（2026-10-10）

| 文件与符号 | 设计原因与不变量 | 守护测试 |
|---|---|---|
| `bank/ledger.py::Ledger.find` | 不同账套编码不同，按名称路径定位；不唯一或不存在时留空，避免把分录记到相近但错误的科目 | 科目路径定位用例 |
| `bank/vouchers.py::_input_policy` | 已申报且有抵扣的月份推定已抵扣，防止重复抵扣；已申报且未抵扣的进项记待认证，在未申报月份转入 | 进项抵扣与增值税测算用例 |
| `bank/workpaper.py::analyze` 角色优先级 | 自动写入的“未知”不能压过后来补充的发票证据，只有人工条目优先 | 人工角色保留用例 |
| `bank/jierui.py::export` | 任一凭证不合格则整月不写出，防止只导入半个月；签名去重防止同一凭证重复导入；编号从该月草稿最小号起，补记凭证不与账套已有凭证撞号 | 导出校验、重复导出、已入账月份补记用例 |
| `bank/vouchers.py::_input_policy` 勾选清单 | 清单已登记的月份里没出现的发票就是未勾选，挂待认证；推定已抵扣会虚增进项、与申报表对不上 | 勾选清单与跨月补记用例 |
| `bank/vouchers.py::build_drafts` 发票读回匹配 | 按税额消耗匹配读回分录，避免已入账发票重复入账；已结账月份的漏记发票补记到首月，不改已结账期间 | 勾选清单与跨月补记、已入账月份补记用例 |
| `bank/vouchers.py::match_booked` | 账套曾把同一人多笔来款合成一张凭证，只在摘要点名的对方流水里找合计组合；对不上就补记或列“账有银无”，不按相近金额硬配 | 合并来款匹配、已入账月份补记用例 |
| `bank/vouchers.py::build_drafts` 已入账月份 | 有账套读回的月份发票与月末计提已入账，再生成会重复入账；只补记银行漏记 | 已入账月份补记用例 |
| `bank/workpaper.py::_assign_statement_id` | 中国银行每页序号重排，行号按整份对账单位置编号，否则第 2 页行与第 1 页撞号并覆盖分类 | 分页序号用例 |
| `bank/vouchers.py::merge_lines` 数量 | 合并同科目分录时数量随金额相加，单位不一致则清空交人工，避免库存数量与金额脱节 | 合并分录用例 |

## 银行流水底稿（2026-10-02）

| 文件与符号 | 设计原因与不变量 | 守护测试 |
|---|---|---|
| `bank/boc.py::_finish_row` | 银行对账单“借方发生额”是账户流出，企业账上记贷方；方向写错会让整套建议分录借贷颠倒 | 解析方向用例 |
| `bank/boc.py::parse_statement_pages` 续行拼接 | 定宽列把中文和长编号折行，插空格会破坏流水号与户名，必须无空格拼接 | 摘要/备注续行用例 |
| `bank/boc.py::_pair_fields` | 回单文本层中标签与值顺序不稳定，只能按同行坐标与下一标签边界配对；折行值与首行左对齐 | 合成回单坐标解析 |
| `bank/matching.py::match_receipts` | 同一流水号可同时对应转账与手续费，必须带金额；多候选不猜 | 流水号匹配用例 |
| `bank/classify.py::suggest` | 依据文本不含户名，户名只在 `aux`，脱敏才能统一替换；建议分录不是凭证 | 端到端私有/脱敏对照 |
| `bank/redaction.py::free_text/scan` | 摘要夹带人名和项目名，只能白名单保留用途词；数字按词边界匹配避免哈希串误报，命中即 fail closed | 白名单、词边界、fail-closed 用例 |
| `bank/workpaper.py::run` | 先构建并扫描脱敏表再写私有表，防止半套产物；`往来单位.json` 只补不改 | fail-closed 不写出、人工角色保留用例 |

## OFD 原票预览（2026-09-08）

| 文件与符号 | 设计原因与不变量 | 守护测试 |
|---|---|---|
| `file_preview.py::_entry_for_source/get_page/_ofd_preview_error` | MuPDF 的压缩包图片读取不能还原 OFD 页面；专用渲染必须逐文件失败，混选 PDF/XML 与系统打开继续可用 | 原预览回归、真实组件混选 API |
| `ofd_rendering.py::_read_package/_font_loader_user_and_roots/OFDRenderer.render` | 第三方解析器可能跟随资源引用，且 OFDRW 2.4.0 `FontLoader.init()` 直接以 `System.getProperty("user.name")` 拼接用户字体目录而忽略 `user.home`；先校验 `ZipInfo.orig_filename`（避免 Windows 分隔符归一化/NUL 截断隐藏原始危险路径），限制 ZIP/XML 后再在 Java 21 权限策略下处理临时副本，并通过匹配当前 `Path.home()` 的 `-Duser.name` 将字体扫描严格约束在当前/隔离主目录（绝不为隔离 `HOME` 放宽真实用户目录授权），不继承主机令牌，超时必须回收 worker，PNG 不落盘 | 不安全路径/XML、容量、超时清理/环境隔离、隔离 `HOME` 字体边界单测与真实原生 OFD 回归 |
| `ofd_rendering.py::_checked_component/_component_signature` | 多文件/多页不能反复读取约 75 MiB 组件；缓存只在全部路径/清单/文件元数据未变时复用，变化须重新哈希，失败清空 | 缓存无重复读取、JAR/清单变更失效测试 |
| `Preview.java::checkGlyphs`、`StaticLoggerBinder` | OFDRW 会吞掉局部绘制异常或省略 null cmap 字形；`getAllLayer()` 已含模板；预检查使用与上游 AWTMaker 相同的 UTF-16/CGTransform 索引，拒绝未映射补充平面字符并阻断绘制告警，避免已知残缺 PNG 冒充成功 | 缺失字形负向、分区中文/金额/图形像素检查 |
| `build_ofd_preview.py`、`COMPONENT_SOURCE_FINGERPRINT` | Java 代码/依赖不在 Python wheel 内，但需要进入核心构建身份；固定输入 SHA、核心源码指纹、组件文件哈希与外层 runtime manifest 分层绑定 | 源码指纹与篡改 JAR 契约，完整/精简 PNG 对比 |

2026-09-08 本附录与开发架构总入口统一以 `main` 的 PR #20 合并提交为产品实现及后续发行源码基线，精确身份见 [分支记录](../BRANCH_STATUS.md)；下文旧分支名只记录来源，不能再作为并行真值。源码 CI 不替代平台成品验收。

2026-09-08 `MonitorState.read_status` 不得持完整 sync 锁，否则 `MonitorBridge.stop` 在请求停止与开始超时前就被长汇总阻断；改为独立状态文件短锁，写入固定 sync -> status 顺序，保留 Windows 原子替换互斥。`test_monitoring.py` 覆盖长锁下状态读取、停止请求与超时可达，以及原有跨进程同步写入串行化。

2026-09-08 `document_index.py::_write_cache_json` 只对 Windows 5/32/33 短暂替换拒绝最多尝试 20 次、累计等待 0.95 秒，保证后台先发布目录快照再发布 ready；持续拒绝和其它错误继续抛出，不能把已完成索引误报失败或无限等待。`test_document_index.py` 以最终状态写入共享冲突与持续错误守护。

2026-09-07 `document_index.py` 注释说明独立进程隔离原生解析 GIL、逐文件提交与 WAL/NORMAL 的断电边界、Windows 原子替换瞬时读失败保留状态。`documents.py::build_outbound_preview` 明确缓存仅定位，当前目录/号码仍是授权边界；`page-documents.js::renderInvoiceChoices` 保留跨页选择且限制 DOM。守护为 `test_document_index.py`、单据预览/导出、Node 大列表及真实浏览器皮肤检查。

2026-09-07 `_filter_invoice_items` 的搜索范围注释解释首页可见字段与旧 API 文件名兼容边界；不能为减少空销售方结果删除源记录或改变识别字段。keyword 必须逐字段匹配，避免字段拼接误命中。守护为 `test_invoice_search_scope_with_large_snapshot`、旧字段契约与 Node 迟到响应检查。

2026-09-07 整合约束：图标是包内固定枚举，Rust 解码只接受已编译 8-bit RGBA；更新失败尝试恢复各表面，Python 收到成功后才保存，防止界面和状态分离。白底 hi. 从同一母版生成 exe 与选择预览。共用关闭控制器后必须换设置脚本缓存版本，否则旧脚本重复声明会使整页初始化失败。Windows marker 使用对齐的重命名缓冲区和 NT 相对路径操作；目录 flush 只忽略明确不支持的错误。守护测试见 app_icon、frontend、tauri_host_rpc、Windows marker 和 lifecycle 契约。

> 本轮状态：只登记注释债，不批量修改生产源码。
> 公共权威基线：单一脱敏根提交；旧私有提交、Tag、包和验证材料不在公开图中。
> 当前边界：`v0.3` Tauri 已有 Host RPC/updater 的专门边界说明，但不能借机重写共享业务核心。
> 原则：注释解释“为什么必须这样做”和“破坏后会发生什么”，不复述 Python/JavaScript/PowerShell 语法；跨功能交接还必须说明上游、下游与顺序。

## 1. 为什么先做地图而不是批量加注释

2026-09-07：`backend.rs` watcher 必须在 owned child 结束后请求 host 退出，否则页面关闭会留下占据单实例的宿主；主动退出先撤销 ownership 避免重入，由两项 Rust 单测和生命周期契约守护。Windows child 无控制台时将 stdout/stderr 写入 owned runtime，避免丢失启动诊断；`WindowsHandle` 的唯一所有权只允许 Send，不增加 Clone/Sync 或放宽 no-reparse。皮肤新工具按钮禁止沿用通用位移动效，全局关闭弹窗不能再只用 settings 页面选择器；Ink Pulse 深色单据预览是用户明确保留的显示选择，不影响 Excel 与真实源票面。组包沿用官网精确白名单，禁止引入网站维护文件，由 portable 验包负向测试守护。

当前复杂逻辑主要由测试和 CHANGELOG 保护，源码中的解释性注释很少。直接按行批量生成注释有三类风险：

1. AI 可能把推测写成事实，让后续开发者更相信错误解释。
2. 大范围改动会制造审查噪声，掩盖换行、编码或缩进等真实行为变化。
3. 注释会和代码一起过时；如果没有关联不变量和测试，它比没有注释更危险。

因此采用“先登记设计原因，后续真实修改到该符号时就地补充”的策略。每次只补与当前变更直接相关的注释，并运行相邻回归。

## 2. 什么值得写注释

应当注释：

- 从代码局部看不出的业务证据边界，例如为什么整数金额必须被拒绝。
- 并发和进程时序，例如 ready 必须在第二次补漏同步后写入。
- 向后兼容原因，例如一个状态为什么同时接受三种 key。
- 安全边界，例如为什么 ZIP 必须先完整校验再写盘。
- 失败保护和恢复语义，例如两阶段重命名如何回滚。
- 看似可以简化但实际不能简化的分支，例如关闭时不能直接删除 PID 文件。
- 跨功能的交接点，例如页面事件为何必须等投影落盘后才发送，或 host 为何必须在后端握手后才开放原生能力。

不应当注释：

- `x += 1`、`return payload`、遍历列表等语法复述。
- 只重复函数名或类型标注的 docstring。
- 没有代码/测试证据的历史猜测。
- 易漂移的行数、测试总数、当前样本数量或本机路径。
- 用 TODO 代替明确任务和验收条件。
- 对每个字段逐行生成相同句式的“保存某某值”。

跨功能衔接注释应紧贴交接或保护分支，至少交代四项中的必要内容：上游输入或状态、下游消费者、顺序或不变量、以及顺序被打破或动作失败的后果。它不要求把每个函数调用串成流水账；能从函数名和类型直接得出的部分应留给代码本身。

## 3. 注释优先级

| 优先级 | 含义 | 处理时机 |
|---|---|---|
| P0 | 数据污染、文件破坏、进程竞态或安全边界 | 下一次触碰该符号时必须补，并跑守护测试 |
| P1 | 兼容、跨层契约或非直觉算法 | 下一次行为变更或重构时补 |
| P2 | 导航性解释，可降低大型文件理解成本 | 拆分/重排模块时补，不单独制造大 diff |

## 4. P0：AppState 编排与事务

| 文件与符号 | 应说明的原因 | 不能破坏的不变量 | 守护测试 |
|---|---|---|---|
| `services/background_sync.py::_run_background_sync_process` 与 `BackgroundSyncService.run_background_diagnostics` | PyMuPDF 等原生解析可能长时间占用 GIL；首轮同步必须在 `spawn` 子进程，而不是把重解析留在 API 进程线程中。retire 和 worker 清理可以并发，`Process.close()` 后读取 `pid/exitcode` 会抛错 | `/` 和 health 不被重解析阻塞；子进程以 `emit_events=false/notify=false` 返回结果，父进程只有在 generation 与完整 TargetProfile 身份仍匹配时才清缓存、更新状态并补发普通同步事件；过期结果只能记 `server.background_stale`；超时事件使用关闭前安全捕获的进程诊断值 | startup child、慢 worker、过期 TargetProfile、关闭后 PID 快照与失败路径 API 测试 |
| `api/app.py::invoice_selection_summary` 与 `InvoiceSelectionService.invoice_selection_summary` | `invoice_key` 是行位置，会在重建后复用，所以请求必须带并复核 `source_path`；业务方法还会做同步文件 I/O 和聚合，必须由异步路由卸载到线程池 | 旧选择不能落到新文件；过期返回 409；selection-summary 进行中 health 仍可调度 | selection-summary 过期/非法/并发 health 测试 |
| `api/app.py::manual_fields/cost_analysis/reference_status` 与 `InvoiceListService.update_manual_fields`、`CostService.cost_snapshot/save_cost_reference_status` | 手改、schema 自愈和状态/工作簿写入都会等待文件锁；留在事件循环会让 health 与其他轻请求饥饿，脱离 profile 锁又会与 monitor 竞争 | JSON 解析后在线程池运行；所有会写投影的路径使用捕获 profile 的写锁；profile 已切换时旧目录可完成自身真值，但不得清当前缓存或发出当前目录事件 | manual fields、cost snapshot、reference status 的 lock/health/stale-profile API 测试 |
| `invoice_selection.py::selection_family_key` / `InvoiceSelectionService._selection_metric_total` | 票头号码和文件名号码必须进入同一命名空间；每个金额字段独立判断冲突 | 同票多格式只计一次；同字段多值整票不计 | selection-summary 去重/冲突/回退测试 |
| `InvoiceRenameService.rename_invoice_files`（`services/invoice_rename.py`）第一阶段 | 临时名先释放所有源名称，避免 A/B 目标互占和顺序覆盖 | 任何 staging 失败都逆序回滚；不覆盖已有非计划文件 | 重命名保持手改与重复目标测试 |
| `rename_invoice_files` 第二阶段 | 全部临时名再提交为最终名，失败时需要同时回滚已提交与未提交项 | 结果必须区分文件已改名但投影重建失败 | 同上；真实目录验收另行执行 |
| `_migrate_renamed_manual_overrides` | 手改状态用源路径作身份，文件改名必须迁移 key | 不丢三项手改，不把旧 invoice_key 当长期身份 | 手改迁移/重建测试 |
| `request_server_shutdown` | stop-monitor 模式必须先停止并复核，失败时保留 WebUI | 响应前不终止服务；monitor 仍 running 时不调度退出 | shutdown API 两种行为测试 |
| `ServerShutdownService.server_shutdown_requested`与 `api/app.py::event_stream` | WKWebView 的 EventSource 可在 shutdown 响应写回后继续持有 SSE；若 generator 不主动结束，Uvicorn graceful shutdown 会一直等待浏览器连接 | 仅在结构化 shutdown 已被成功接受后关闭 SSE；失败会重置 shutdown 标记，普通 EventSource、事件游标与 heartbeat 语义不变 | shutdown 后 SSE EOF API contract、public-preview smoke contract |
| `tauri_public_preview.py::build` 与 `verify_tauri_public_preview.py::_verify_receipt_verification` | 首次验包需要读取尚未写入 verifier 输出的 receipt；若把这一中间态当作公开验收成功，损坏或未完成的 receipt 可被误作发布证据 | pending record 仅可由组包器首轮显式接受；随后写入 exact verifier JSON 并绑定实际 DMG SHA-256，默认 verifier 必须再次通过，字段扩展、篡改或不完整一律拒绝 | macOS public-preview receipt finalizer、builder stdout/stderr/timeout contracts |
| `finalize_server_shutdown` | 正式启动器 PID 可能不是 Uvicorn `os.getpid()`，且关闭期间可能启动新实例 | 仅当 PID 文件内容仍等于请求快照时删除 | shutdown finalize 测试 |
| `BusinessDossierService._scan_business_dossier/business_dossier/open_business_dossier`（`services/dossier.py`） | 公司资料夹是导航边界，不是新的扫描根；完整递归和每链接重复扫描会拖住页面，即使前端超时服务端仍会继续工作 | 单次 `os.scandir` 有目录项/时间上限、跳过符号链接；迭代途中 `OSError` 保留已累计项并以 `unreadable_entries` 标为下界；只打开业务资料夹或当前 watch_dir 内路径，open 同步路径经线程池 | business dossier API/有界扫描/iterator-OSError/线程池与首页刷新容错测试 |
| `BookkeepingService.bookkeeping_*`与 bookkeeping repository | 做账状态写入跨进程且必须绑定当前资源 revision | 只经严格仓储/写锁/CAS；坏 schema 保留原文件并 fail closed | 全部 bookkeeping 状态/API 测试 |
| `AppState.__init__` 构造全部领域服务（`services/*.py`）的 provider 与回调参数 | 切换 watch_dir 会替换 AppState 的 TargetProfile 与 config；服务若在构造时捕获对象，后续做账会落到旧公司资料夹。服务若自建锁，做账写入就不再与目录切换和其它 AppState 写入串行 | 活动目标、config、公司资料夹与成本明细路径一律经回调实时读取；传入的是 AppState 同一把 RLock；单据另经回调读取出库目录与首页勾选校验，切换出库目录后预览/导出不得落到旧目录 | `test_bookkeeping_service_follows_watch_dir_switch`、`test_bookkeeping_writes_wait_for_the_app_state_lock`、`test_document_service_follows_watch_dir_and_outbound_switch`、`test_document_export_waits_for_the_app_state_lock`、`test_cost_service_follows_watch_dir_switch`、`test_cost_view_waits_for_the_app_state_lock`、`test_business_dossier_follows_watch_dir_switch`（资料夹不取锁，只守护目录跟随；做账经它取公司目录，做账那条测试同时覆盖）、`test_preview_print_service_follows_watch_dir_switch`、`test_preview_creation_waits_for_the_app_state_lock`、`test_selection_service_follows_watch_dir_switch_and_live_invoice_list`（另守护发票列表回调每次现取）、`test_selection_summary_waits_for_the_app_state_lock`；所有服务另由 `tests/test_appstate_service_wiring.py` 按服务参数化守护（锁、活动目标、config 为 AppState 同一对象），并检查 AppState 不再长出转发方法。跨服务回调必须是每次现查的 lambda：构造后在服务实例上打桩（如 `state.settings.outbound_invoice_dir_text`）才能传到其它服务，变异核对时提前绑定方法对象会使 `test_outbound_partial_preview_and_status_reuse` 失败 |

<a id="invoice-guards"></a>

## 5. P0：票头、金额与同票纠偏

| 文件与符号 | 应说明的原因 | 不能破坏的不变量 | 守护测试 |
|---|---|---|---|
| `extraction/parsers.py::_normalize_money` | 8-20 位纯数字高度可能是发票号/对象号；上限用于阻止编号污染 | 不把号码片段当金额；合法小数/货币格式仍可用 | 三个金额防污染/合法金额测试 |
| `_extract_pdf_amount_triple/_text_from_pdf` | 票面汇总金额可能早于身份值，购销方后又有重复明细金额；拼接页文本会制造跨页伪证据 | 保留 `\f` 页边界；只收锚点有限窗口内带货币符号的有序候选；唯一且差额不超过 `0.02`；总额来自票面 | 三元组安全边界与真实 48 票影子对照；2026-11-17 增合计行锚点、不征税对与逐字分行购销方，真实 53 票影子对照只有 3 张空值补齐 |
| `_ofd_positioned_text_objects/_fill_from_ofd_layout` | OFD 标签框与值可能重叠；不同页面的坐标重用，拼接会误把不同页的购销方或金额视为同一组 | 单页且同一文档最多一个模板才补空；一购一销且不同名；合计行与小写各唯一、算术成立；结构化金额与坐标不一致时整组不补 | `test_ofd_layout_fills_only_missing_parties_and_amounts`、`test_ofd_layout_never_overrides_or_mixes_with_structured_values`、`test_ofd_layout_does_not_mix_values_from_different_pages`、`test_ofd_layout_amounts_reject_incomplete_or_rated_rows`、`test_ofd_layout_parties_need_both_sides` |
| `_first_money_near` | 160 字符窗口会跨票头、汇总和明细区域，把首个无关金额当标签值 | 只读标签同行或下一非空行的独立货币值；不恢复全文最大数 | 同行/紧邻/跨逻辑区域金额测试 |
| `_extract_einvoice_value_sequence` | 某些电子票按“所有标签后集中输出值”，但主体后的数值也可能只是单价和明细金额 | 必须先锁定 20 位号和日期，只接受两个主体；金额交给独立证据链 | digital invoice value sequence 与两个明细小数拒绝测试 |
| `_clean_company_candidate/_party_value_is_suspicious` | 大写金额、数字对象、地址/项目/标签常被误当主体 | 宁空勿脏；短个人主体仍允许 | 个人销售方与可疑主体纠偏测试 |
| `_ofd_text_objects/_ofd_custom_tag_refs/_record_from_ofd_structured` | `CustomTag` 只给对象引用，真实文本在 `Content.xml` | 结构化优先，缺失时才回退全文 | OFD 结构化票头测试 |
| `apply_invoice_family_corrections` | XML/OFD/PDF 可靠性不同，但不能覆盖有效冲突或人工字段 | 购销方只补空/纠脏；分类只补空，非空冲突保留 | 同票购销方/分类补齐与冲突测试 |
| `classification.py::classify_invoice` | 大类和业务样式是独立证据集合，未知标签不能默认成标准 | 公司/项目词不触发；`XT` 仅显式标签精确值 | 完整分类测试文件 |

<a id="cost-guards"></a>

## 6. P0：成本坐标、评分与公式

| 文件与符号 | 应说明的原因 | 不能破坏的不变量 | 守护测试 |
|---|---|---|---|
| `cost_analysis.py::_find_header_layout` | 不同业务版式列宽不同，必须从可靠表头中心动态推边界 | 至少项目/金额/税率/税额；无可靠表头不猜 | 多版式表头与无表头拒绝测试 |
| `_group_words_by_baseline` | PDF 同一视觉行的文字 y 值会轻微偏移 | 容差聚类不能让相邻真实行合并；税额轻微提前仍同一行 | 税额基线提前测试 |
| `parse_cost_rows_from_words` 的 pending/continuation | 有的 PDF 金额先于项目名，项目名也可能跨行 | 只在有限 y 距离归并，专属列不能挤进金额列 | 业务版式分类成本测试 |
| `_cost_validation` | 有行不等于可信；票头除税和税额要分别验证 | 两项各自容差 `0.02`，差异显式进入校验 | 候选评分/校验测试 |
| `_select_cost_analysis` | 结构化格式优先只用于同分决胜，校验可靠性更重要 | 先 score/有行/可用，再 XML>OFD>PDF | 同票候选评分和并列优先测试 |
| `stock_average_unit_price*` | 库存成本按数量加权；不能替换成行单价算术平均 | 缺少任一必需值时返回空，不把坏行作零 | 均价双口径/缺失行测试 |
| `purchase_reference_average_unit_price_with_tax` | 采购参考刻画每次采购单价，行权重相同 | 不参与库存金额和开票参考基数 | 双口径测试 |
| `_reference_key` 与 `costs.py::_reference_aliases` | SHA1 分隔键兼容旧系统，旧明文/规范化键仍需读取 | 新保存归一到 SHA1；四字段不能加入销售方/票号 | 旧 SHA1/兼容状态测试 |
| `_invoice_reference_summary/_build_reference_rows` | 开票参考按成本单价（不含税 + 不可抵扣税金）、行级加价和本公司销项税率计算 | 8% 仅 fallback；每行独立；公式在工作簿、API、保存与 page-costs 四处一致；无 `tax_profile` 时等同旧的一般纳税人 13% | 行级加价与统计测试、税务设置测试 |
| `input_tax_deductibility/reference_cost_basis` | 一般纳税人只有专票与旅客运输普票可抵扣，其他普票税金计入成本；小规模全部计入 | 类型未确认时按不含税并标注，避免识别缺口抬高参考价；通行费普票未单独识别，会按不可抵扣计 | `test_cost_reference_general_taxpayer_adds_ordinary_invoice_tax_to_cost`、`..._unconfirmed_invoice_type_...` |
| `_write_reference_status`（两处） | 改写状态 JSON 时保留顶层 `tax_profile` | 重新汇总合并工作簿状态、只保存行状态都不能清掉公司税务设置 | `test_rebuild_status_writer_preserves_tax_profile`、`test_cost_tax_profile_change_keeps_locked_snapshot_and_survives_row_saves` |
| `read_outbound_summary/outbound_reference_fields` | 销项只在手动重新汇总时读取并缓存到工作区；只采用销售方为本目录进项购买方的票；比对不改保存的已开数量 | 开具目录是全局设置，切换公司后可能指向别家；手填可能早于销项归档，自动覆盖会改动已开快照 | `test_outbound_summary_dedupes_formats_and_ignores_other_companies`、`test_outbound_compare_states_follow_hand_entered_quantity`、`test_bridge_rebuild_reads_outbound_invoices_into_cost_reference` |
| `canonical_reference_rows/merged_status_item/_migrate_statuses_to_catalog` | 品目表改名即合并；已开状态在保存品目表时一次性迁移（合并相加、拆分按数量分摊）；规格不改大小写、不去 E 后缀 | 合并 / 拆分不能丢已开快照；18E 与 18 是不同牌号；无品目表时分组键不变，旧状态无需迁移 | `test_item_catalog_merges_names_and_keeps_saved_invoiced_snapshots`、`test_item_catalog_split_shares_merged_status_by_quantity`、`test_item_catalog_spec_normalisation_finds_status_saved_under_old_key` |
| `reference_invoice_id/reference_exclusions` | 开票参考“移除”只是排除，不删文件、不改明细与已开状态；来源发票整张移除 | 用户要求可恢复且不动发票目录；按发票号整张排除，避免同票在不同品目里一半计入一半不计 | `test_reference_exclusions_remove_and_restore_rows_without_losing_status`、`test_reference_exclusions_remove_source_invoice_from_row` |
| `referenceColumnIndex` / 底部操作条 | 草稿联动按列 key 定位；批量操作只在勾选 / 有草稿时出现 | 新增列（来源）与重排不会让联动写错格；减少常驻按钮 | 前端契约测试 `test_cost_page_keeps_required_controls` |
| `finishCostViewSwap` / `renderCostChrome` / `setText` | 切换 sheet 只渲染目标表；空表先保高度、渲染后先测量再释放；未变数据的自动刷新只更新状态文字 | 空表测得约 620px 的高度上限会让页面瞬间变短、滚动被拉回顶部；整页重绘与重复写 DOM 是“突兀”的来源 | 前端契约测试 `test_cost_page_keeps_required_controls` 与浏览器 A/B 验收 |
| `CostProjectionService.save_reference_status::locked_part` | 已开金额代表保存当时的业务快照，新增明细只能增加未开 | 数量变化才按比例重锁；只改加价不重价已开部分 | 快照锁定/新增汇总/改加价测试 |
| `_read_reference_status_from_workbook` | 旧目录可能只有工作簿状态，没有完整 JSON | 只作兼容兜底，恢复后写结构化 JSON | 工作簿恢复测试 |

<a id="monitor-guards"></a>

## 7. P0：Monitor 与进程真值

| 文件与符号 | 应说明的原因 | 不能破坏的不变量 | 守护测试 |
|---|---|---|---|
| `monitoring/state.py::is_pid_alive` Windows 分支 | 本地化 `tasklist` 文本和 PATH 不可靠，系统句柄才是进程真值 | access denied 表示进程可能存活；STILL_ACTIVE=259 | PID 当前进程测试；Windows 真机验收 |
| `MonitorState.acquire_lock/cleanup_stale_lock` | lock 文件存在不等于 daemon 存活；O_EXCL 防并发抢锁 | 活 PID 的 lock 不清；stale lock 先隔离再建新 lock | live duplicate/stale lock 测试 |
| `file_signature/detect_source_changes` | 周期扫描要轻量，事件只是提示，最终以路径+mtime_ns+size 确认 | 无变化不重解析；增删改集合明确 | monitor rebuild/periodic 测试 |
| `sync_excel_manual_edits` | Excel 可能被占用，且只允许三字段成为覆盖 | 不可读时 GUARD_BLOCK；不接受其它列手改 | schema/手改同步测试 |
| `MonitorSynchronizer.run_sync` 决策矩阵 | 缺产物、schema 旧、源变化、手改和 force 的处理不同 | schema-only 可只刷新；无变化只 heartbeat；全重建后保存 processed | monitoring 同步与 schema 测试 |
| `MonitorState.sync_write_lock`、`MonitorSynchronizer.run_sync` 与 `MonitorControlService.bridge_rebuild` | daemon、startup child 与手动重建可同时命中同一 TargetProfile，单进程 `AppState._lock` 不能保护跨进程投影写入且会阻塞 API | 以 TargetProfile `state_dir` 为键取得可重入线程锁和 OS 文件锁，覆盖整段读取、决策、投影与 monitor 状态写入；不同 profile 不互相串行 | monitor overlap 与手动重建相邻测试 |
| `BackgroundSyncService._retire_background_process_async/_wait_for_background_sync_result` | 切换目录或新的 startup sync 不能让旧子进程无限扫描/写入；等待它退出也不能卡住请求入口 | superseded worker 独立有界 terminate/join；等待结果有总 deadline；仍未退出只记录 `server.background_worker_retire_timeout` 诊断，不覆盖活动 TargetProfile 真值 | startup child EOF、超时、retire 测试 |
| `daemon.run_monitor` 两次 startup_sync | 第一轮扫描与 Watchdog ready 之间存在漏事件窗口 | observer/兜底初始化后必须再补漏，再写 ready=true | bridge ready 和新文件事件测试 |
| daemon 的 `queue.Queue` 合并 | Watchdog 会产生连续 create/modify/move 事件 | 取得首事件后 1 秒归并，最终仍走签名判断 | daemon event 测试 |
| `MonitorBridge.status/_wait_for_ready/start` | 仅见 PID/lock 不能向用户报告启动成功 | lock PID、status PID、running、ready 必须一致 | bridge start/stop 测试 |
| `MonitorBridge.stop` | stop flag 是协作停止，超时才强制杀进程 | 停止后清 flag/stale lock 并返回真实复核状态 | bridge 生命周期测试 |

## 8. P0：皮肤、单据与文件安全

| 文件与符号 | 应说明的原因 | 不能破坏的不变量 | 守护测试 |
|---|---|---|---|
| `services/skins.py::_safe_package_path` | ZIP 路径可能使用 `/`、`\`、盘符或编码绕过 | 拒绝绝对、盘符/协议、`.`/`..`/空段 | unsafe ZIP 测试 |
| `validate_skin_zip` | 解压即写盘会造成 zip slip 或放入可执行内容 | 先完整校验路径、类型、大小、重复、symlink、加密，再写 runtime | 皮肤导入/拒绝测试 |
| `_validate_css` | CSS 可通过 import/url 加载远程或可执行内容 | 只允许包内存在的相对静态资源 | CSS 安全测试 |
| `SkinService.import_skin` | 导入替换应以临时目录完成，内置皮肤只读 | imported 仅在 runtime；同 id 内置不覆盖 | 导入、替换、存储隔离测试 |
| `ink-pulse/skin.css::ink-pulse-page-in` | Chromium 可在 transform 动画终止帧为 `none` 时仍保留 identity matrix，让 `body` 成为 fixed containing block | `body` 入场 keyframes 只允许 opacity，不得使用 transform/filter/perspective/will-change 等可建立 containing block 的属性 | Ink Pulse CSS 完整 keyframes 属性契约；滚动后真实浏览器验收 |
| `documents.py::_ensure_detail_rows/_finish_document_layout/document_layout` | 插行不会自动移动行高和打印范围；合并单元格不能按 nth-child 分配列宽 | 移动合并与行高、复制行样式、扩展打印范围；预览消费模板真实列宽 | 5/15 行双单据布局测试 |
| `documents.py::_inbound_detail_rows` | 同票副本不能重复增加入库数量；相同来源内重复行仍是真实明细 | 仅折叠完整明细一致的不同来源，冲突阻断且不重写 CSV | 重复来源与冲突导出测试 |
| `DocumentService.document_inbound_selection/export_inbound_document`（勾选身份由 `DocumentService._validated_inbound_selection` 经 `InvoiceSelectionService` 校验） | 页面草稿可能跨目录或列表身份已变化 | 同一锁内验证 target、key/path、真实源文件到逐票写出；已有文件跳过/副本 | 批量身份、缺明细、已有文件保护测试 |
| `page-documents.js::exportBatchInbound/loadPreview` | 写请求结果不确定时重试可能重复生成；旧预览可能迟到 | 不确定结果停止剩余且保留；请求序号拒绝迟到预览 | Node 停止、断网与预览竞态检查 |
| `documents.py::rmb_uppercase` | “零”的跨四位组规则非直觉，普通数字格式化不能替代 | HALF_UP 到分；万/亿跨组零正确 | RMB 零位测试 |
| `documents.py::_save_workbook` | 直接保存目标可能留下半写工作簿 | 同目录临时文件后 replace；占用错误上抛给用例层 | 单据导出/占用测试 |
| `targets.paths.path_is_under_root`（预览/打印服务与 DocumentService open/export 共用）| 客户端不能提交任意本机路径让服务打开/覆盖 | 路径由服务端计算且必须位于入/出库受控根 | 任意路径拒绝、出库范围测试 |
| `storage/files.py::atomic_write_json/write_csv_rows` | 状态和投影被并发读取，半写正文会造成错误恢复 | 同目录临时文件 + `os.replace`；保持 CSV BOM | monitoring/cost/API 相邻测试 |

## 9. P0：Windows 启停和发布

`local_http.rs::read_framed`：服务端成功状态不等于完整响应，完整响应也不要求 TCP 正常关闭；204 在响应头完成，Content-Length 在足量字节完成，chunked 在合法终止块完成。只在无明确 framing 时依赖正常 EOF，不能把 reset 普遍当成功。共同总预算防止慢分片拖延，重复身份头/长度冲突/截断继续阻断；守护为同文件的分片、reset、截断、真实保持连接和超时测试。

`backend.rs::MAX_OPENAPI_RESPONSE_BYTES`：FastAPI 全量 `/openapi.json` 随路由增长已超过 128 KiB（`v1.0.0` 实测 140,330 字节），共用 128 KiB 会在严格握手阶段稳定触发 `response_too_large` 阻断启动；而 `desktop-host-proof`/`health`/`preferences`/`shutdown`/`/` 仍应维持紧凑上限以防异常回环响应无界占内存。因此通过 `probe_backend_at`/`local_get_at` 将 1 MiB 上限严格限定在 `OPENAPI_PATH`，其余探针保持 `MAX_HTTP_RESPONSE_BYTES`（128 KiB）；守护为 `backend.rs` 的大 OpenAPI 握手通过/超限拒绝与非 OpenAPI 保持 128 KiB 拒绝单测，以及 `tests/test_tauri_lifecycle_contract.py::test_tauri_handshake_response_limits_cover_actual_fastapi_endpoints` 对真实 FastAPI 端点体积与必需操作的跨层契约。

`backend.rs` 在失败清理前记录 Python PID、尝试次数、耗时和存活状态，避免用户把清理后的无监听误解为端口从未可用。错误不含 proof、challenge 或业务正文；守护为 HTTP error redaction 与 child 提前退出回归。`main.rs::start_surface` 的浏览器兜底只在已握手后的窗口错误上触发；用户等待时 child 可能退出，故确认后必须 fresh 重验，不能降级为只看 health.ok。守护为 accepted/declined/ownership_lost/browser_failure 的纯编排测试。

`main.rs` 的 setup 错误必须在 setup 闭包内部消费并提示：Tauri 将该闭包推迟到事件循环，直接返回 `Err` 会触发 panic，无法被 `Builder::build` 的错误分支捕获。清理 owned backend 后记录失败标记、展示诊断并请求退出；`--no-startup-dialog` 仅用于自动化且不能吞掉日志/退出码。守护为 `test_gui_setup_failure_is_presented_before_requesting_exit` 和实际冲突成品运行。

单实例路径必须在 runtime 尚不存在时解析最近的现存父目录，并统一 Windows extended path 前缀；否则首次启动与目录建好后的第二次启动会派生不同锁标识。守护为 `first_launch_and_existing_runtime_have_the_same_instance_key` 及全新隔离状态的重复启动验收。

启动冲突诊断：GUI host 没有可见 stderr，BAT 退出也会带走控制台，失败必须进入独立日志与原生提示；BAT 弹窗前释放 startup mutex，避免用户未关弹窗而阻挡重试。`startup_diagnostics.rs` 的监听查询不依赖 CIM；进程快照/health 自报只作线索，不能授予 ownership。官方单实例锁按 EXE/runtime 区分，防止测试包静默唤回另一个目录的正式包。`api/main.py` 在 app import 前检查端口，避免已知失败仍构造 AppState 并安排同步。守护为 Windows 真实监听与 PS7/PS5.1 冲突测试、Rust 路径锁隔离/监听 PID/字段白名单测试及 CLI 零业务初始化回归。

`InvoiceHub.Windows.psm1::Test-IHProcessIdentity`：Windows venv 转发到基础 executable 后会保留 venv 的 argv 首项。两者分别属于启动上下文的可信 Python 集合才允许继续匹配精确模块/root/config；不能以二者字符串相同作为前提，也不能省略任一匹配。守护为 `test_process_identity_accepts_venv_redirect_without_loosening_scope`（PS7/PS5.1、直接 Python、venv、release 单候选与外来 executable/命令/模块/目录/配置/额外参数负向）和正式根 BAT 启停。

| 文件与位置 | 应说明的原因 | 不能破坏的不变量 | 守护验收 |
|---|---|---|---|
| 根启动/停止/迁移 BAT | 名称是用户第一视图，两个停止入口语义固定，迁移必须是显式旁路动作 | stop 只停 WebUI；stop-all 才停 monitor；迁移只复制白名单设置 | 正式 BAT 与迁移矩阵 |
| 四个正式 BAT 的 PowerShell 选择 | PowerShell 7 可能来自固定 Program Files，也可能只由 Microsoft Store App Execution Alias 暴露在 `PATH`；固定路径缺失不能直接推导为只有 5.1 | 保留 `INVOICE_HUB_FORCE_PS51=1`；先验证固定 PS7，再安全解析并验证 PATH `pwsh.exe`，无可运行 7.x 才回退 5.1；参数原样转发 | 中文空格目录中的 PATH PS7/强制 PS5.1 动态 BAT 回归与成品真机验收 |
| `InvoiceHub.Windows.psm1::Get-IHHealth` | PS5.1 在 JSON 未声明 charset 时会用旧代码页解释 `Invoke-WebRequest.Content`，使真实 UTF-8 中文路径在 JSON 仍可解析时悄然损坏 | 从 `RawContentStream` 原始字节显式按 UTF-8 解码后再 `ConvertFrom-Json`；不放宽 PID、配置、runtime、build/package 身份 | 无 charset 本地 HTTP health 在 PS7/PS5.1 的中文空格路径动态回归、正式 BAT 身份闭环 |
| `InvoiceHub.Windows.psm1::Ensure-IHDirectory/Ensure-IHFileSlot` | runtime 目标可能被同名文件/目录占位 | 冲突先隔离且后缀不覆盖，父目录存在后再写日志/PID/state | 冲突路径、正式启动测试 |
| `Get-IHOwnedServer/Wait-IHReady` 及启动判重 | stale state/PID、同命令不同 root/config 和外部端口占用不能冒充本服务 | 首页、端口、PID、Python、模块、root、config、package/build identity 全部匹配 | 连点/并发/stale/占端口验收 |
| `Open-IHBrowser` | 系统壳成功派发已是本次打开成功；注册表只用于壳失败后备 | 同一 URL 最多派发一次，不因前台判断重复打开 | 正式默认浏览器验收 |
| `release/build_core.py` 的 Git snapshot/allowlist | 仓库含本机配置、运行态、发票和开发资产，工作树还可能有未跟踪文件 | 精确 clean commit + 明确白名单；本机 config 永远跳过；两次 ZIP SHA 相同 | release/source snapshot、ZIP 清单检查 |
| `release/verify_portable.py::_verify_windows_member` | 单仓库中的 `scripts/docs/requirements` 同时存在开发和另一平台内容，Python 完整 runtime 也携带非产品文档与机器绑定 launcher；只有顶层 allowlist 会允许这些文件伪装进已重写内容清单 | Windows ZIP 只接受精确文件/子树；macOS 路径、Swift/bundle、Mac 锁、Unix Python runtime 和大小写变体的 `python/Doc`、`python/Scripts` 先于内容清单校验 fail closed | release 反向注入参数化测试、Windows 成品验包 |
| `release/verify_portable.py::_verify_archive_structure` 的 `tests` 作用域 | 哈希锁定的上游 wheel 可以合法携带测试资料；全局按路径段拒绝会阻断未被裁剪的真实依赖，但全局放开又会让项目测试和基础 runtime 测试混入成品 | 仅大小写不敏感地允许 `python/Lib/site-packages/**/tests/**`；其它 `tests` 及全局禁用成员仍拒绝，获准文件继续执行依赖内容扫描并进入 runtime tree、逐文件 manifest、SBOM/锁身份和 ZIP SHA；不得按包名硬编码、裁剪 wheel/改 RECORD 或排除哈希 | 完整 ZIP 正向依赖测试、项目/基础 runtime/缓存/秘密反向注入、Task 4 wheel 来源证据和成品验包 |
| `WINDOWS_REPACKAGE_CONFIG.json` / `windows_release_config.ps1` | 版本、Python、包名、锁和证据目录散落在脚本/手册会让 Agent 拼出不同构建；把当前 commit 写入同一提交又会形成自引用 | 固定参数进入可哈希 JSON，并在任何 effectful 构建步骤前与 `version.py` 和派生路径核对；RC_SHA 始终由交接消息单独提供 | Windows release contract、source snapshot、构建收据与真机初始化 |
| `initialize_windows_repackage.ps1` / `verify_release_source.ps1` 的原生命令输出 | `Select-Object -First 1` 会提前终止 native 上游；全新严格模式进程可能因此没有当前作用域的 `$LASTEXITCODE`，预设为零又会掩盖真实失败 | 先完整捕获输出并立即保存退出码，检查成功后再取第一行；实时日志只使用完整消费上游的管道 | 全新 `pwsh -NoProfile` 成功/缺失远端引用动态回归、Windows release contract |
| `test_windows_release_contract.py` 的初始化器动态夹具 | pytest 临时目录可能位于小容量系统卷；直接读取该卷余量会让“fresh PowerShell 身份/receipt”测试在真实 RC 磁盘充足时仍偶发触发生产 10 GiB 门禁 | 只在测试子进程内覆盖文件系统余量：固定 20 GiB 验证成功与 receipt，低于配置阈值 1 字节验证 fail closed；生产配置和初始化器不增加测试开关、不降低阈值 | fresh `pwsh -NoProfile` 成功、缺远端、低磁盘三条动态回归；Windows release source gate |
| `prepare_windows_test_environment.ps1` | 源码门禁需要精确 3.14.6 和 pytest，测试子进程又可能覆盖父进程 `PYTHONPATH`；把测试依赖或源码绑定装入正式 runtime 会破坏 runtime tree 与成品最小依赖 | 独立 test Python/wheelhouse 同时安装 Windows runtime 锁与 test-tools 锁，并在其自身 site-packages 写受边界校验的 `.pth` 绑定当前 RC `src`；正式 runtime 只安装产品锁且不携带 `.pth` | Windows release contract、测试环境收据、monitor/API 子进程导入、Windows 真机完整回归 |
| `prepare_windows_runtime.ps1` 的产品 `Doc` 裁剪 | Python Manager x64 完整 runtime 没有 no-doc 变体，官方 SSL 文档含私钥示例，会被成品严格扫描正确阻断；放宽 scanner 会扩大真正凭据泄漏风险 | 保留只读 `base-python/Doc`；每次复制后只删除产品 `python/Doc`，并在依赖安装、smoke 和 runtime manifest 前完成 | Windows release contract、真实 runtime 双重建、portable 反向注入与 SHA parity |
| `prepare_windows_runtime.ps1` / `runtime_manifest.normalize_windows_runtime` | pip 26.1.2 vendored distlib 会把安装时刻和当前 staging 绝对解释器路径写进 console launcher；RECORD 哈希随 EXE 漂移，复用同一 runtime 的双组装无法发现 | 安装期间强制 `SOURCE_DATE_EPOCH=315532800` 并在 `finally` 恢复；随后删除产品不使用的顶层 `Scripts`，用 CSV 规则删除对应 RECORD 行，再生成 runtime manifest；不得从 tree/ZIP hash 排除这些差异 | 环境恢复/顺序契约、规范化幂等测试、不同目录真实 runtime 连续重建、在线/离线 ZIP parity |
| `prepare_windows_runtime.ps1` / `build_windows_portable.ps1` 的 `-B` 与无缓存检查 | Python `-I` 隔离模式会忽略 `PYTHONDONTWRITEBYTECODE=1`，且 `normalize-windows` 后的 `pip check`、import smoke、`runtime_manifest write` 与 `build_core` 直接调用准备好的 `python.exe`，不加 `-B` 会重建 `Lib/__pycache__` 触发 Tauri portable 打包门禁 | 从 `normalize-windows` 起全部产品 `python.exe` 调用显式传 `-B`（隔离检查传 `-I -B`），并在 `prepare_windows_runtime.ps1` 末尾发现任何 `__pycache__`/`.pyc`/`.pyo` 时立即 fail closed | `test_windows_release_contract.py` 静态顺序/参数契约、`-I -B` vs `-I` 动态无缓存回归、Windows 实机 Tauri portable 组包 |
| `scripts/dev/run_tests.ps1::Invoke-IHPythonCheck` | PowerShell 的 `$LASTEXITCODE` 会被下一个外部命令覆盖，延迟统一检查会把 pytest 红灯伪装成整体通过 | 每个 pytest/compileall 命令返回后立即 fail closed；后续检查不能掩盖失败 | Windows source runner 静态契约、GitHub Windows CI |
| `.gitattributes` / `build_windows_portable.ps1` 的源码归档 | `git archive` 会应用主机 Git 的文本转换；Windows `core.autocrlf=true` 可在相同 commit 下改变普通文本字节，而 Core Build ID 按字节计算；反过来用 `* text` 固定换行又会把既有 PNG/WebP/字体 blob 强制归类为文本并污染 checkout | 只用 `text=auto eol=lf` 固定自动识别的普通文本，二进制保持 `-text`，BAT/PS1 继续 CRLF；Windows archive 显式使用 `core.autocrlf=false`，不得以调整构建主机配置或强制全部文件为文本取代 fix-forward | 临时 Git 仓库保留历史二进制 blob，以 autocrlf=true 全新 checkout 验证 clean tree 和二进制字节，再以 true/false 实际 archive 验证二进制字节与 Core Build ID 均相同 |
| Windows handoff 文档中的 lock SHA | 已有 Windows 工作树可在属性变化后继续保留 CRLF 物理字节；从该工作树计算并固化 SHA 会让全新 LF RC 的 receipt 被错误阻断 | 期望 SHA 只取精确 RC 的 LF Git blob、禁用 autocrlf 的 archive 或全新 LF checkout；true/false fresh checkout 与 archive 必须都得到和 blob 相同的两份 lock，三份 handoff 文档引用同一固定 SHA，旧 CRLF SHA 必须消失 | Windows release lock checkout/archive 动态契约、Task 2 receipt 审计、三份 handoff 文档契约 |
| 发布契约中的隔离 Git checkout | GitHub `actions/checkout` 默认提供浅仓库；临时仓库从该源 fetch `HEAD` 时若不允许更新浅边界，会在真正校验换行与 archive 前因没有 `FETCH_HEAD` 停止，本地完整仓库则无法暴露该缺陷 | 保持 CI 浅历史；测试临时 fetch 显式使用 `--update-shallow` 继承已知边界，并在 `--depth 1 --no-local` 源仓库中动态回归，不以全局 `fetch-depth: 0` 掩盖夹具假设 | Windows release lock checkout/archive 契约、Windows/macOS GitHub Actions |
| `scripts/dev/generate_synthetic_release_fixture.py::main` | Windows CI 捕获 stdout 时子进程可能使用不能编码中文路径的本地代码页 | 机器可读 JSON stdout 必须保持 ASCII-safe；解析后还原 Unicode，磁盘上的 XML/OFD/README/manifest 仍为 UTF-8 | 强制 `PYTHONIOENCODING=ascii` 的中文路径发布回归 |
| `release/content_scan.py::scan_release_text/scan_release_tree` | 第三方 wheel 和 Framework 可能保留上游 runner 构建路径，按自有源码策略扫描会稳定误报；完全跳过又会放过高置信凭据 | 自有源码/core 拒绝凭据赋值与具体用户路径；仅哈希锁定依赖前缀允许 provenance 路径，GitHub token/私钥仍阻断 | release、source snapshot、Mac/Windows 发布契约与成品验包 |
| `_packaged_default_config` | 发布包必须可重建空目录且不能泄露本机业务路径 | 相对 `./发票文件`、`./运行状态`，recent 为空，OCR 禁用 | release 测试、真实包验收 |
| `settings_migration.import_settings` | 覆盖安装会混淆旧进程/缓存与新代码，整目录复制可能带入业务数据；迁移时重写有效显式启动方式会违背偏好可恢复性 | 新目录安装；只导入配置/偏好白名单；备份目标；保留有效导入的 `desktop` 或 `browser`，Windows portable 对新 desktop 选择的拒绝由运行时策略处理 | 偏好损坏曾导致配置先被替换。两份预检后暂存，第二次替换失败回滚；见 `tests/test_settings_migration.py` 和 `scripts/dev/rehearse_upgrade.py` |

## 9.1 P0：macOS 进程、桥接与构建握手

| 文件与符号 | 应说明的原因 | 不能破坏的不变量 | 守护测试 |
|---|---|---|---|
| `LocalBackendController.start/handleExistingBackend` | 一次控制请求失败不改变后端来源；匹配的存活 Process/PID 仍属于当前壳 | owned 不能被误降级 external；未知服务不能被提升 owned | Swift ownership 状态机测试 |
| `terminateOwnedBackendForAppQuit/finalizeOwnedBackendExit` | SIGTERM 已发送不等于进程已退出，提前清真值会留下无人管理写入者 | 仅确认 `isRunning=false` 后清 process/PID/ownership；删除 PID 做内容 CAS | Swift cleanup 与 Python 静态契约 |
| `WebOriginPolicy` 与 WK delegates | script message handler 注册在 WebView 配置级，外部页面/子框架不能继承原生能力 | 只允许预期 `127.0.0.1:<port>` 主框架；外部导航、message、open panel 拒绝 | Swift origin/navigation 测试 |
| `BuildHandshake.evaluate` | health 可能来自旧后端或源码 fallback，单向必需能力检查不能发现 manifest/health 漂移 | manifest_present=true；build/API/W9/能力/路径三方一致；health PID 必须为正整数 | Swift handshake、`test_build_manifest.py` |
| `BackendPaths` / `PythonCommandResolver` release 分支 | 当前目录或系统 Python fallback 会让正式 App 接入 checkout/本机环境且不可复现 | `InvoiceHubReleaseMode` 只接受 `Contents/Resources/invoice-hub-core` 与内嵌可执行 Python；core/marker 无效立即拒绝 | Swift release resolver 与 Mac 发布契约 |
| `verify_macos_release.sh::verify_macos_platform_boundary` | Mac 构建器当前复制列表虽精确，但真实分发资产仍需独立验证，不能只相信构建脚本或收据 | staging、Sparkle ZIP 和 DMG 内 App 都拒绝 Windows 脚本、锁与 `.exe/.dll/.pyd` runtime | macOS release 静态契约、真实三份 App 布局验收 |
| `prepare_release_runtime.sh` 的上游平台裁剪 | 固定 python-build-standalone runtime 自带三个 Windows shell helper，pip/distlib 还带六个 Windows console launcher；把整个 runtime 列为例外会让真实平台污染逃过分发门禁 | manifest 前只删除精确九项；随后全树扫描，任何其它 BAT/CMD/PS1/PSM1 或 EXE/DLL/PYD/MSI/MSIX 仍 fail closed；验包器不放宽 | macOS release contract、离线 runtime 复验、真实三份 App 平台边界 |
| `build_release.sh` / `verify_macos_release.sh` 的签名模式 | App 做 ad-hoc 不会自动让新建 DMG 容器带签名；无模式验签又无法区分 developer-local 与正式发行 | internal 在验证前对 DMG `codesign --force --sign -`，并要求三份 App 加 DMG 都是 ad-hoc、无 Authority/Team ID；formal 继续要求 Developer ID/Team ID/notary；两个 expect flag 精确互斥 | macOS release contract、内部实际 DMG artifact-only 验收 |
| `verify_macos_release.sh` 的内嵌 Python 检查 | 已签名 staging App 在首次验证后若被 `pip check`、import smoke 或 `content_scan` 新增 `.pyc`，首次可通过但普通复验会因 seal 漂移失败；`-I` 还会忽略 `PYTHON*` 环境变量 | 对所有目标 App 的 Python 命令同时设置 `PYTHONDONTWRITEBYTECODE=1` 与 `-B`；普通验证必须可连续重跑，artifact-only 通过不能替代 staging 幂等门禁 | macOS release contract、普通验证连续复跑、pyc 数量和 codesign seal 前后检查 |
| `InvoiceHubSparkleUpdater` 与 `LocalBackendController` 更新恢复 | Sparkle 替换 App 时旧 monitor 仍可独立运行，直接 relaunch 会留下旧 core 写入者；而 startup gate 尚未释放时更新 token 会故意拒绝恢复；外部兼容服务也不能被当前壳擅自停止 | 仅 current owned token 可安装、写标记、停/恢复 monitor；新启动先严格握手并转为 verified owned running、释放 startup gate，再可读取 marker 恢复；取消/失败恢复，external/失败启动不触碰 monitor | Swift marker/gate 生命周期回归、updater/bridge contract、真实取消/失败/成功升级 |
| `BackendLifecycleToken/BackendLifecyclePolicy` | shutdown、monitor、rebuild 和 termination handler 会在 await 期间交错；启动失败清理会自行 finalize 并推进一代 | 完成时 generation/phase/ownership/health/Process PID 仍匹配才可写状态；更新代次不可被覆盖，external 不可升级或停其 monitor；仅预期尝试的下一代 stopped 可恢复原始启动错误 | Swift 交错状态机测试 |
| `InvoiceHubAPIClient.verifyRequiredRoutes` | 数据型状态接口可能扫描阻塞的业务目录，不能作为构建兼容探针 | 实取静态页面；API 只通过有界 `/openapi.json` 校验注册 | Swift URLProtocol 测试、shell 静态契约 |
| 未签名开发 `.app` 的 TCC 目录授权 | 重建可能改变 macOS 识别的代码身份；严格握手按设计不扫描业务目录，因而可以在 `watch_dir` 不可读时仍通过 | 不把 `health.ok` 当目录权限真值；先用日志诊断，用户明确允许后经真实 `NSOpenPanel` 重选保存，并复验 `background_status=ready`、手动重建和源文件预览 | 真实开发 `.app` 与受保护包外目录验收 |
| `build_and_run.sh` stale PID 清理 | 探测期间新实例可能改写 PID 文件，读首行也可能错误接受混合内容 | 读取整个纯数字文件；旧/当前快照相同且旧 PID 已死才删除 | shell 静态契约、`bash -n` |
| `build_and_run.sh::server_argv_matches_expected_identity` | argparse 长选项缩写可以让额外 `--conf/--confi` 改变实际 config，但表面仍保留预期 `--config` | 只接受真实 `python -m invoice_hub.api.main`、唯一分离且精确的 `--config <path>`；TERM/KILL 前复用同一谓词 | Darwin argv 动态测试、shell 静态契约 |
| `api.__init__/api.main` | 包初始化发生在 `-m ...main` 执行前，急切导出会额外创建默认 AppState；argparse 默认接受长选项缩写 | 包级工厂惰性；CLI 禁用 `allow_abbrev`，root/config 生效后只实例化一次 | CLI 子进程守护测试 |
| `file_preview.py` 与 `page-index.js` 的预览闲置续租 | 票面渲染数据敏感且可能很大，但页面用 blob 展示时不会继续访问后端；固定创建时起算的 TTL 会在弹窗仍打开时过期 | 15 分钟改为闲置超时；成功内容访问和轻量 keep-alive 滑动续租；关闭弹窗停止续租；`404/410` 自动用原勾选快照重建并保留文件/页码；不放宽 watch_dir、源签名、作业数/页面/像素/缓存上限或持久化边界 | preview 服务/API/前端契约，macOS OpenAPI 严格握手测试 |
| `invoice_printing.py` 的短期 job | 打印票面数据同样敏感且可能很大，用户选择又可能在重建后指向不同文件 | 复核 `invoice_key + source_path` 和 watch_dir；TTL/数量/页面/像素/缓存上限；不写 SQLite 或投影 | print 服务与 API 测试 |
| `WebPopupConfigurationPolicy.installRestrictedPrintBridge/createWebViewWith` | WebKit 把新窗口的内部状态交给 delegate 回调提供的 `WKWebViewConfiguration`；另造配置会破坏该生命周期，直接继承又会泄露主窗口 bridge | 必须复用 callback 提供的 configuration，只替换其 user-content controller，并且仅注册 `invoiceHubMacPrint` | Swift popup configuration / origin / print policy 测试 |
| `WebPopupPolicy/WebPrintPolicy` 与 `WebView` 打印子窗口 | WebKit child window 默认会继承配置级消息能力，普通 popup 不能成为原生能力逃逸路径 | 仅 trusted main frame 的 exact about:blank；只允许同端口、无 query/fragment 的同一登记 print job 路径（可重载），子窗口只注册 print handler | Swift popup/origin/print policy 测试 |
| `PrintPopupRegistry/PrintPopupQuarantine/windowWillClose` | AppKit/WebKit 没有在关闭窗口后可安全释放整张 WKWebView 对象图的完成回调；在 close callback 或猜测的定时回合释放会触发 teardown 崩溃 | 关闭时先撤销消息接收并从 active registry 移除，再把 window、WebView 与 handler 强引用到进程生命周期 quarantine；SwiftUI 重建也不得手动清 delegate/config 或提前释放它们 | Swift popup quarantine 与 close-during-print 测试；2026-07-31 真实开发 `.app` 的系统面板取消和子窗口关闭无新增 IPS |

## 10. P1：兼容与跨层契约

| 文件与符号 | 建议解释 | 关联测试 |
|---|---|---|
| `common.js::api/beginActivity/setBusy` | 并发读取必须等最后一个响应 JSON 完成才收回提示；失败必须清理；轻量续租不能周期闪动；按钮原节点/尺寸/禁用态需要完整恢复 | frontend_interactions 的并发、JSON 失败、续租静默、重复 busy 与按钮恢复 |
| `common.js::bindNavigationTransitions/bindStickyControls` 与 app.css | 原生导航不额外延时或先清空页面；浏览器返回/取消要清理状态；皮肤 overflow-x:hidden 可能制造错误的 sticky 滚动容器，必须由 clip 和实测顶栏高度保护；预览、合计与关闭弹窗的 html/body 滚动锁必须高于这些全局 overflow 规则 | Node 导航恢复、预览/前端静态契约；真实桌面/窄屏、内置皮肤和 no-skin 滚动与弹窗 |
| `system-controls.js` 与 `common.js::connectEvents` | 全局电源总要确认，设置入口保留记住偏好；后端必须明确接受同一行为才结束 SSE，避免把正常关闭报告成断线；失败保留 WebUI 与选择 | Node 确认/取消/重试/归属/SSE、shutdown API、共享模板 HTTP 契约 |
| `api/app.py::_template` | 关闭片段只读取固定本地文件并在普通模板标记处注入，不能从 URL 接受模板路径；保持每页唯一弹窗与同一控制器 | business_pages_share_power_dialog_and_versioned_controls |
| `api/app.py::_resolve_event_stream_cursor` | 显式 `after`、`Last-Event-ID`、默认最新游标的优先级用于避免历史回放请求风暴 | SSE cursor 两项测试 |
| `api/app.py::cache_versioned_assets` | 只有带 `?v=` 的成功静态/皮肤资源才能 immutable；无版本资源不能长缓存 | 前端/API 静态契约 |
| `api/app.py::active_skin_link` | 服务端在 body 首次绘制前写入校验后的皮肤身份并加载 CSS，防止暗色换页闪白；backend/no_skin 必须跳过 | 皮肤页面注入、持久化与恢复 API 测试 |
| `appearance.js::prepareStylesheet` 与切换处理 | CSS 必须先成功加载才写入 skin 状态，失败不能持久化坏外观；切换已加载 link 保留业务 DOM 与未保存草稿；保存响应未确认不自动重试 | frontend_interactions 的加载顺序、双击、失败恢复和草稿测试；真实默认/深色/恢复入口 |
| `generate_desktop_icon.py` | 本地 OFL 字体和固定坐标避免主机字体造成图标漂移；纸白母版、Windows 多尺寸和 macOS 容器必须来自同一设计，tray 保持 8-bit RGBA | test_desktop_icon 的生成一致性、容器、透明度和小尺寸对比；Tauri IHDR 契约 |

| 文件与符号 | 设计原因 | 保护条件 | 关联测试 |
|---|---|---|---|
| `web/static/css/app.css` 的设置移动端规则、做账和勾选合计基础规则 | 缺失媒体查询结束大括号不会删除选择器，却会让桌面端完全丢失基础布局并被皮肤通用规则覆盖 | 共享基础规则必须位于顶层；透明金额卡点击层、三列金额卡和弹窗网格不能只在窄屏生效 | 前端 CSS 大括号层级契约；Ink Pulse、无皮肤和真实桌面浏览器验收 |
| `page-costs.js::positionCostFormulaTooltip` 与 `app.css::.cost-formula-tooltip` | 按钮移到切换栏左侧后，固定 `right:0` 的 460px 浮层越过视口左缘；皮肤 `:is()` 无法匹配 `::after`，深色下箭头保持白色 | 每次 hover/focus 实测并夹在视口 12px 内、避开 `.topbar`，上方不足翻到下方，仍不足则限高由 `__body` 滚动（不裁箭头、不用 `overscroll-behavior: contain`）；浮层内部滚动不触发重算以免 `scrollTop` 归零，`::before` 悬停桥覆盖按钮间隙，`max-width` 按 `clientWidth` 写入；箭头 `background: inherit` | 前端静态契约；无头 Chrome 多宽度/翻转/矮视口与默认、no_skin、Animal Island、website-dark 实测 |
| `web/static/css/app.css::.detail-cost-body` | 有界 Grid 会把多个隐式 `auto` 行压到容器高度内；项目卡又用 `overflow:hidden` 收圆角，结果是汇总卡占满项目、规格表被静默裁掉且外层没有可滚动溢出 | 隐式项目行使用 `max-content` 并从顶部排布；单项目表格保留自身有界滚动，多项目高度交给外层 `overflow-y:auto`，纵向滚动链仍为 `auto` | 前端静态契约；Ink Pulse、Animal Island、`?no_skin=1` 多项目真实浏览器尺寸与滚动验收 |
| `invoice_print.html::waitForImage/waitForPrintableFrame/requestBrowserPrint` | `load` 早于图片解码/首次绘制时会让首次打印预览抓到空票面；固定 A4 会覆盖 A5，打印态 `100vw/100vh` 又会随预览页框重算形成反馈，表现为持续加载/跳动或额外空白页；浏览器仍只暴露打印对话框近似生命周期 | 首印等待 `decode()` 与两次渲染帧；命名页只声明方向；票面使用页框百分比且只在后续票面前分页；文案不得把对话框打开写成打印成功 | 打印前端契约 + Chrome/Edge A4/A5 真实验收 |

| 文件与符号 | 建议解释 | 关联测试 |
|---|---|---|
| `targets/paths.py::target_id_for` | casefold 的目录身份是 Windows 语义，16 位只作档案目录 | paths 测试 |
| `targets/paths.py::serialize_config_path` | 项目内相对保存用于便携，包外绝对保存用于用户目录 | settings/documents 路径测试 |
| `summary.py::summary_schema_needs_refresh` | CSV 与 XLSX 必须一起检查，旧表头会触发后台自愈 | summary schema 测试 |
| `CostProjectionService.needs_schema_refresh/refresh_schema_from_current_detail` | 仅表头升级时不应重解析全部源票，且必须保留状态 | cost schema refresh 测试 |
| `_sync_status` | 成本同步按同票来源组而非文件数统计 | same-invoice format count 测试 |
| `InvoiceListService._summary_rows` | `mtime_ns+size` 只做进程内 CSV 读取缓存，不是源发票变化真值 | API 列表/后台同步测试 |
| `platform/windows.py::run_native_dialog` | 子进程 cwd 必须是项目根，避免 config 目录破坏模块导入 | picker mock + Windows 真机 |

| 文件与符号 | 设计原因 | 保护条件 | 关联测试 |
|---|---|---|---|
| `release/build_manifest.py::deterministic_build_id/load_build_manifest` | 构建身份必须覆盖实际共享输入，字段缺失不能伪装成兼容包 | 排除本机缓存；无效清单返回 manifest_present=false；capabilities 不丢失 | build manifest 测试 |
| `release/package_manifest.py` 与 `runtime_manifest.py` | 仅 core build 相同不能证明平台包、Python 或依赖相同 | package ID/平台/架构/类型/source/lock/core 闭环；runtime tree SHA 与 import probe 对应 | identity/dependency/release/Mac/Windows contract |
| 退休包的 embedded `source_commit` 与公开历史净化 | 重写公开 ref 会生成不同 commit SHA；若仍把退休包挂到新 Tag，会让 Release 表示的源码与包内身份不一致 | 退休包只留在私有备份；公开二进制必须从新版本重新构建，并在获授权的 all-ref 验证后发布 | 历史净化执行记录、release identity/provenance tests |
| `UpdateService.fetch_update_feed/check` | 更新检查发生在本地业务进程内，任意 URL、DNS/代理卡死、慢重定向正文、实例检查锁排队或坏缓存都可能扩大攻击面或阻塞使用；调用方 wall deadline 与操作系统何时调度 daemon worker 是两个独立时序，短预算测试不能把后者误作前者的前置条件 | 固定 HTTPS 白名单和重定向复核；3s/5s/256KB；总时限覆盖 DNS/代理、headers、redirect 和逐块 read，redirect body 直接关闭；不可取消 transport 至多保留一个 worker；deadline 测试先测调用方返回耗时，再独立等待 worker/gate 收尾；实例锁 nonblocking，忙碌调用只返回非持久化 offline，不覆写 checking/cache；失败保留最后有效 ETag/feed 且不享受成功 TTL | update service host/timeout/cache/error/worker-gate/并发 service-check 测试 |
| `parsers._is_synthetic_release_fixture` | Windows/macOS 发布主机可共同使用的 PDF fixture 需要内置 Latin 字体，但泛化英文标签会把普通业务 PDF 误投影为发票 | 只有固定双 synthetic marker 同时存在时才启用其英文别名；普通英文 invoice-like 文本必须留空 | synthetic fixture 与 ordinary-English negative release tests |
| `update_metadata.generate_release_metadata` | 手工构造的 provenance 或分别调用格式化/写盘函数会绕过发行前身份门禁 | 唯一公开生成入口先 finalizer 再格式化/写盘；私有 helper 不是授权机制，公开权限由受保护的 Release/Pages 凭据控制 | update metadata orchestration/parity 测试 |
| `manual_update_metadata.generate_manual_release_feeds` / `stage_pages_site.py` / `UpdateService._artifact_candidates` / `AboutService._safe_direct_download_url` | 已发布的 `v1.0.0` 客户端在 `latest.json` 上只接受 `windows-only` 或带 Sparkle 签名的三产物格式，不能伪造假签名骗过旧版，同时新客户端需支持无签名双平台（Windows portable/nsis + macOS preview-dmg）直下并隐藏失效的自动安装按钮 | 新客户端改读 `updates/stable/manual.json`（`scope=dual-platform-manual`，禁含 `macos-arm64-sparkle`），生成器从真实产物与已终验（`verification.complete=true`）构建收据同时产出锁步的 `manual.json` 与 `latest.json`；`stage_pages_site.py` 拒绝误删非专用/含未知文件/重叠源树的 `output_dir`，按文件存在性强制要求 JSON 对象防止 `null` 绕过，并在出现 `manual.json` 或启用 `--require-paired-feeds`（`pages.yml` 默认开启）时强制成对过 parity 校验；正式 `dmg`/`sparkle` 绝不降级匹配 `preview-dmg`；`download` 链接仅放行当前 `available` 产物且严格匹配白名单 `/releases/download/<tag>/<filename>`；`can_auto_install` 只看宿主开关、不读取进程内 approval | `test_manual_update_metadata.py`、`test_update_service.py`、`frontend/tests/settings.spec.ts` |
| `source_snapshot.inspect_tagged_source_tree` / `release/provenance.py::_verify_sparkle_embedded_core` | 归档 manifest 可以自称任意 tag，checkout 工作树也可能有未跟踪内容，ZIP 同名条目或盘符路径会让“读取到的 core”与用户预期不一致 | 公开 Feed 只能接受固定 Tag commit `git archive` 重建后与归档在 commit/tree SHA/文件数/core build 全部相等；Sparkle ZIP 必须无重复、加密、链接和不安全路径 | source snapshot 与 release provenance 回归 |
| `SourceCredentialEditor.vue` 与 `build_core._collect_source_files` | 私钥示意首行会被编译进工作区并触发组包拒绝 | 提示只描述粘贴范围，保留扫描器对完整首行的拦截 | `tests/test_release.py::test_current_core_inputs_pass_release_scan` |
| `website/style.css` 的 `.table-scroll` | 绝对定位的读屏表头若相对页面定位，会将整页撑宽 | 在表格滚动容器内定位，保留列名和局部横滚 | `wave0_ux_e2e.mjs` |
| `scripts/dev/tauri_version_sync.py::synchronize` | 平台独立验包器须保留固定版本，不能从待验包自证。先核对全部派生输入再写，限定桌面锁条目与具体字段，避免误改 Python 运行时、第三方依赖或脚本换行 | `version.py` 是唯一产品版本来源；`--check` 发现任一派生字段漂移必须失败，`--write` 是唯一写派生字段入口 | `tests/test_tauri_foundation.py` 的同步/单点 drift 回归 |
| `scripts/dev/tauri_doctor.py::evaluate` / `tauri_bootstrap.py` | 开发机缺少 Rust、pnpm、证书或平台 SDK 时，自动安装会改变开发机信任和签名状态，且会把环境偶然性伪装为项目准备完成；rustup 与 Corepack shim 甚至可能在普通 `--version` 探测时下载缺失工具，而两者也会按子进程 cwd 选择 toolchain/package manager | 默认只报告版本、锁、固定 origin 和 SDK；全部 probe 与版本同步从请求的项目根启动，Rust/Cargo probe 强制 `RUSTUP_AUTO_INSTALL=0`，pnpm probe 强制 `COREPACK_ENABLE_NETWORK=0`，`--require-ready` 缺 Rust/Cargo/Cargo.lock 必须非零，只有显式 `--install-js` 能消费已有 pnpm lock | Tauri doctor fail-closed、root cwd、rustup 与 Corepack 环境传递回归；受控工具链到位后才运行 Rust 聚焦测试 |
| `tauri_doctor.py::_find_executable/_windows_sdk_check` | 普通 Visual Studio/Build Tools 会把 `vswhere.exe` 安装到固定 Installer 目录而非 PATH；`vswhere -latest` 的零退出也可能只是没有匹配实例，或匹配实例没有 C++ workload；没有 `ProgramFiles(x86)` 时把 SDK 路径相对化会把调用目录误作系统 SDK | Windows 只在固定 Installer 路径或 PATH 找到 `vswhere` 后，要求 `Microsoft.VisualStudio.Component.VC.Tools.x86.x64`、非空安装目录、`ProgramFiles(x86)` 和实际 Windows Kits Include 版本目录；否则 `--require-ready` 必须继续失败 | Tauri foundation 的 bundled-vswhere、MSVC/SDK 和缺 Program Files 诊断回归；Windows 真机仍需验证真实 toolchain |
| `tauri-doctor.ps1` / `tauri-bootstrap.ps1` | PowerShell 找不到外部 `python` 时不会可靠设置新的 `$LASTEXITCODE`，直接转发或退出旧值会把未运行的诊断误报成功 | 先解析 `py`，再解析 `python`；两者均缺失显式 `exit 2`，外部命令后空的退出码也归一为失败 | Tauri foundation PowerShell fail-closed 静态契约；Windows 真机验证包装器 |
| `.cargo/config.toml` | 直接 Tauri crate 的声明 MSRV 不会自动限制 Cargo 默认选择较新的传递依赖，首次解析已选择 Rust 1.88 依赖而违背项目的 Rust 1.85 约束 | 保持 `incompatible-rust-versions = "fallback"` 并提交审查过的 lock；不得手工篡改传递依赖或因刷新 lock 随意升级工具链 | Tauri foundation lock contract、受控 `cargo check --locked` |
| `src-tauri/src/main.rs` checkout guard、`BackendHost::launch`、`startup_surface` 与退出收束 | 精确 crate/lock 不能把源码 checkout 变成可连接的 host；child/watch/handshake/setup 任一步漂移都可能授权未知服务；Tauri/AppHandle 引用环使 `Drop` 不能承担退出；predefined Quit 可绕过 `ExitRequested`；更新重启若重复关闭已停止 backend 会把正确 relaunch 当普通失败，而普通 Quit 若穿过 active commit 又会中断不可逆事务 | manifest 缺失状态 `78`；fresh HMAC/identity 后 arm watcher；surface 失败先 structured shutdown/kill+wait，全部成功才 release gate/manage，updater activation 再晚于 manage。普通 ExitRequested 在 commit reserved/executing 时 prevent，其他普通退出 structured keep-monitor；只有 `relaunch_prepared` 跳过重复 shutdown。禁止 predefined Quit，外部终止不作承诺 | lifecycle 静态 guard/order/menu/setup/update-exit contracts、locked binary check 与既有 Cmd-Q smoke |
| `src-tauri/src/monitor_recovery.rs` | updater/relaunch 期间若只凭 PID/路径停止 monitor，child exit、路径替换或 stale marker 会触碰外部 monitor，失败后也可能丢失原运行义务 | 每个 marker/bridge 操作前后复核 released lease；只暂停 ready monitor，已有/损坏/跨 scope marker 不覆盖。Store 固定从 strict identity `runtime_dir` 打开；Unix descriptor/no-follow/flock/directory-sync 与 Windows handle-relative/no-reparse 不变量不变。startup restore 只有 later `running && ready` 才清 marker，失败保留 marker、WebUI/backend 诊断和 updater failed 状态 | recovery contract 加 startup activation/order lifecycle contract；L10-E macOS arm64 marker/runtime 样本已通过，Windows 与真实更新事务仍待验收 |
| `src-tauri/src/monitor_bridge.rs` 与 `api/app.py::_monitor_recovery_response` | 固定 endpoint 不是 ownership proof；把 bearer secret 发给候选端口、只验请求不验响应、允许 body/replay 或宽松解析都会让错误进程伪造恢复结果 | 固定 enum/loopback/空 body/有界超时；backend-private secret 不发送，fresh challenge 对 request domain+method+path+empty-body hash 做 HMAC，response 再绑定 exact status/body hash；Python 拒绝 incomplete/tampered/non-empty/replayed 请求，Rust 拒绝 missing/duplicate/tampered proof 并常量时间验证。普通 bridge 调用保持原语义 | Rust bridge 10 项与 Python auth valid/tamper/replay/body contracts；L10-E 已调用隔离 owned monitor 的 authenticated start/status 与普通 stop，未调用真实更新事务 |
| `src-tauri/src/update_coordinator.rs` | 将未验签 bytes 交给 installer，或吞掉 pause/install/relaunch 的恢复错误，会把不可逆动作放在证据边界外并留下停机状态 | `VerifiedUpdate` 只能由 Tauri `Update::download` 内置验签后的 promotion 产生；严格 download+verify -> pause -> install -> relaunch，并同时保留 primary/restore。Coordinator 仍纯 trait，Host adapter 才持有真实 `Update`/bridge/platform relaunch | coordinator unit/contract 与 Host RPC wiring static contract；真实 updater/install/relaunch 仍待授权 |
| `src-tauri/src/backend.rs::BackendLifecycleAuthority` | 为 recovery seam 复制 child/ownership/lifecycle 状态会让 lease 与 host 真值漂移，clone 也可能只复制句柄而漏掉代次验证 | authority 只 clone `BackendHost` 已有 `Arc` 和 child PID；capture/revalidate 继续检查 generation、phase、startup gate、health/owned/process PID 和 state scope | backend lifecycle unit tests、`test_tauri_lifecycle_contract.py` |
| `backend.rs::load_bundle_manifest/compiled_bundle_manifest_hash_matches` | 只检查 manifest 是否存在会让源码 checkout、替换过的 bundle manifest 或错误 bundle root 获得同一 host 启动路径 | 必须对原始 manifest bytes 做 SHA-256，并与只在 staged-manifest 签名 host 编译时注入的 `INVOICE_HUB_BUNDLE_MANIFEST_SHA256` 完全相等；缺值、缺文件或任一字节差异均在连接/窗口前 exit `78` | lifecycle Rust manifest-hash contract 与 locked offline desktop check |
| `tauri_dev_app.py`、development schema-3 manifest 与 `INVOICE_HUB_DEV_STATE_ROOT` | 裸 checkout 不应因为测试方便而读取用户 Application Support 或可连接任意 localhost；把工作站路径写入 manifest 又会让同一构建在另一用户下失真，state root 落入 bundle、macOS `.app/Contents` sibling 或包住 bundle 又会污染资源 | development assembler 只 stage allowlisted core、绝对 venv launcher 及其 SHA，host 只接受显式、已存在、绝对、canonicalize 后与 bundle/core 和完整 `.app` 容器双向不包含的 development state root，且在启动 Python child 前清除；release/缺失/相对路径 fail closed | L8-S `.app/Contents` sibling path/child-environment contracts 与一次隔离 L9 smoke |
| `backend.rs::updater_from_json`、`tauri.dev.conf.json`、`tauri_dev_app.py` recovery 变体与 `tauri_recovery_smoke.py` | 为验证 startup restore 而打开通用 development updater 会把任意 Feed/key 误带进脏工作树，也可能让 runner 自己触发 check/install 后把恢复样本误写成更新证据；插件配置缺省为 `null` 又会在 runtime manifest 覆盖前退出 | ordinary development/internal-alpha 始终 disabled；development enabled 只接受固定不可达 HTTPS loopback endpoint、无验签能力 sentinel 和精确三字段对象。overlay 空 `pubkey` 只提供可反序列化对象，不含 endpoint/权限；hash-bound manifest 和 Rust parser 再提供精确 sentinel。runner 预写 `auto_check_updates=false`，只允许 health/status/stop，按 plist/manifest/health/path 身份确认后才 stop，并仅清理自己创建的进程组 | Rust exact-tuple/extra-field test、development staging/plugin-placeholder tests、recovery runner plist/allowlist/path/identity contracts，以及 L10-E macOS arm64 startup-recovery 样本；真实 Feed/download/install/restart 不在样本内 |
| `platform/host_rpc.py::_send` | 默认 `urllib` opener 会读取 `HTTP_PROXY/http_proxy`；即便 Host RPC URL 已被校验为 loopback，bearer token 仍可能被交给环境代理 | 为每个 private Host RPC 请求创建 `ProxyHandler({})` 的 opener，强制直连已验证的 private loopback listener；保留固定 enum、origin、超时与脱敏错误，不把 token 带入任何代理或日志 | `test_tauri_host_rpc.py` direct no-proxy transport contract |
| `src-tauri/icons/icon.png` | Tauri 的编译期 context 可以接受 PNG，但 macOS tray 在实际初始化时要求可用的 8-bit RGBA 数据；16-bit RGBA 只在首个真实 app launch 暴露问题 | 图标保持 8-bit RGBA，并用 IHDR 回归锁定位深/颜色类型，避免把 tray 初始化异常误归因为生命周期或端口错误 | Tauri icon IHDR contract 与 L9 development app smoke |
| `host_rpc.rs::HostUpdater` 与 `AboutService.check_for_updates/install_update`（`services/about.py`） | 普通 cache 检查不能授权安装；无时限网络、caller metadata、响应前副作用、并发 commit 或平台退出差异都会造成越权、悬挂或半更新 | Hosted API 保持 strict fresh-200/version approval 和非阻塞锁；HTTP install 只接 `{}`/脱敏 503。Host metadata/download 5 秒，完整 `Update` 和域分隔 artifact ID 不公开。Enabled runtime 只在 gate release/manage 后 startup restore；install 原子 consume/reserve，spawn latch worker，flush exact success 后 execute。writer/spawn/latch loss `CommitLost` 无副作用；coordinator 执行 verified download -> pause -> install -> relaunch，Windows callback 与 macOS prepared restart 分开；active commit 拒绝并发与普通 Quit | Host RPC deferred commit/disabled/concurrency/artifact tests、lifecycle/static/API contracts；真实 Feed/update 仍待平台验证 |
| `AboutService.check_for_updates` 的 hosted lock-contended 分支 | 只读 busy 结果若仍穿过统一的 `append_event`，会等待 SQLite 写入，破坏“立即/非持久化”并使锁竞争成为可被存储压力放大的路径 | 竞争分支在 `busy_result()` 后直接返回，不调用 metadata/candidate、不清 approval、也不写 `updates.checked`；成功与非竞争检查保持既有事件语义 | Host RPC Python blocked-append-event 并发样本 |
| `platform/host_rpc.py` 的 picker 预算与 `api/app.py` 的四条 picker route | Rust dialog 可以合法等待 120 秒，较短 Python timeout 会在原生面板仍有效时伪造失败；未经映射的 private channel 错误会使外部响应语义漂移或泄露连接细节 | Python 等待 125 秒，保留 5 秒响应余量且不无限等待；四条 route 只将 `HostRpcError` 固定映射为脱敏 503，未配置 Tauri 时仍走既有 Tk | `test_tauri_host_rpc.py` timeout/route 静态契约与 FastAPI picker runtime contract |
| `release/provenance.py::_verify_macos_distribution_artifacts` / `verify_macos_release.sh` / `verify_sparkle_update.swift` | macOS 收据可记录构建期结果，却无法证明发布时的 DMG、ZIP 或 Ed25519 sidecar 尚未被替换；checkout 工作树脚本也不是 Tag 版本发行物的信任根 | finalizer 只接受 schema 4、`developer-id-notarized`、`com.invoicehub.release` 与 v4 verifier，从已解析固定 Tag 取验证器并用 `--artifact-only --expect-notarized` 验证实际 DMG/ZIP；已签名 App 的 `SUPublicEDKey` 必须匹配后才验 ZIP 原始字节，内部收据与布尔值仅审计 | release provenance、metadata CLI、macOS release contract；真实 Developer ID/公证/DMG/Sparkle 成品验收 |
| `bookkeeping.status/mapping_migration` preview/apply | 预览与执行之间资源可能变化，迁移又不可静默丢历史状态 | 同锁重验所有 SHA/revision/binding/backup；启动时不自动迁移 | bookkeeping migration 测试 |
| `bookkeeping.batches.finalize` | 页面未看到结果不能证明未入账，重复观察必须幂等 | success/failed/unknown 证据互斥；同 observation hash 重放原 receipt | bookkeeping export/finalize 测试 |

## 11. P2：大型文件导航注释

这些注释适合在未来拆分模块时增加短区块标题，不应单独制造批量 diff：

- `services/app_state.py`：组装根；只保留锁/活动目标/config、health，以及切换 watch_dir 与删除所选两条跨域编排，领域服务以公开属性暴露、路由直接调用（ENG-08）。各用例区见 `services/` 下的领域服务（文件地图逐一列出）。
- `projections/cost_analysis.py`：格式清洗、均价/详情拆分、加价/快照、PDF 坐标、XML/OFD 明细、状态兼容、分组/工作簿七个算法区。
- `web/static/js/page-settings.js`：只在真实拆分模块时为目录、运行、皮肤、偏好、关闭、诊断区保留导航标题。
- Windows 启动器：预检、判重、进程启动、就绪探测、状态写入、浏览器派发的阶段标题。
- `bookkeeping/`：状态仓储、提案/决定、映射、迁移、导出和批次观察区；只在真实拆分时补导航标题。
- `LocalBackendController.swift`：探测/启动、严格握手、owned 控制、显式关闭和 App 退出收束阶段。

区块标题必须稳定描述用例，不写“下面做某某”的流水账。

## 12. 推荐注释形态

一个高价值注释通常只需一到三行：

```python
# invoice_key is a row position, so source_path must be revalidated after rebuilds.
# Otherwise a stale browser selection could target a different invoice.
```

兼容原因可以这样写：

```python
# Read both SHA1 and legacy plain keys; existing watch directories may predate
# the hashed status format. New writes always collapse aliases to the SHA1 key.
```

跨功能流程可以这样写：

```python
# 先提交成本投影，再发送 `costs.updated`：页面收到事件后会立即重读该文件。
# 若先发事件，页面可能读到半写入状态并将其显示为同步成功。
```

不要把 `Why/Invariant/Compatibility` 模板机械复制到每处。能用更清楚的函数名、数据模型或拆分消除困惑时，优先改结构；注释只保留无法从局部代码推出的原因。

## 13. 后续逐点补注释流程

1. 在本页找到被修改符号和优先级。
2. 回看对应测试与 `CHANGELOG.md` 历史，确认原因有证据。
3. 先确认上游输入、下游消费者、顺序/不变量和失败后果；在最靠近交接或保护分支的位置写简短注释，不要在文件头重复整篇架构文档。
4. 若代码行为已改变，先更新本页的原因和不变量，再写源码注释。
5. 跑表中守护测试及任务导航要求的相邻回归。
6. 在 CHANGELOG 说明补了哪个设计原因、验证了什么，而不是只写“增加注释”。

<a id="review"></a>

## 14. 注释审查问题

- 删除这条注释后，熟悉语言但不了解业务的人会误删哪个保护？
- 注释描述的是当前代码和测试能证明的事实吗？
- 它是否解释了为什么，而不是逐字翻译代码？
- 跨功能流程中，开发者能否从注释立刻识别输入来自哪里、结果由谁消费，以及为何不能改写当前顺序？
- 交接失败、乱序或绕过校验时，注释是否说明会破坏的状态、用户可见结果或安全边界？
- 是否包含会很快漂移的数字、路径、分支状态或样本规模？
- 行为变化时，关联测试会失败并提醒更新注释吗？
- 它是否意外承诺了未启用能力，例如正式 OCR、云部署或 SQLite 发票主存储？

## 14.1 独立官网交接约束

`version.py` 将 `LOCAL_WEBSITE_PATH` 与远端 `WEBSITE_URL` 分开，防止官网本地化把更新 Feed 一起改成本机地址；设置 JS 仅为官网放行固定相对路径，下载仍要求 HTTPS。`website.py` 的资源清单被 HTTP 与各组装器共同消费，防止漏带离线字体/图标或公开维护目录；路由跟随选定 Web bundle，返回脱敏缺失提示。导航同窗口进入官网，只在 localhost 的 `/website/` 下提供返回设置，避免依赖桌面壳弹窗，也不影响未来公网导航。守护包括 Node 导航脚本、官网资源 unittest、API 与 build manifest 契约。

`website/demo-data.js` 的入口注释限定合成数据与业务 API 隔离；`website/app.js` 在筛选、合计和 CSV 导出交接处解释可见选择重验与合成来源边界，并在 dialog 打开处说明双滚动根锁定。`website/paper-scene.js` 在动画调度处说明 30 fps、屏外和后台停止，以免官网占用持续业务处理资源。`website/scripts/preview.cjs` 只服务官网目录，不能把仓库或发票目录当静态根。对应守护为 Node 演示/资源契约，真实滚动、焦点与画布验收需浏览器；本轮未获访问许可，不声称已覆盖。

内容补充在 `summarizeDetails` 说明票头与明细独立口径，在 `printPlan` 说明缺 PDF 整批阻断且官网仅动画；五层 Canvas 缓存处说明独立移动与文字清晰度，命中区/键盘/触屏交接注释说明不影响标题操作且减少动态效果直接切换。相邻守护为明细多维分组、PDF 回退/阻断、税额分位守恒和动画收敛测试。做账和 OCR 状态文案依据当前源码；独立税率计算器只称概念预览。

触屏 `pointerleave` 先于 click，不得像鼠标离开那样提前清除 pinned 状态，否则第二次轻点无法归拢；最近分支注释与 Node VM 连续轻点断言共同守护。

## 15. 相关入口

- [开发架构总入口](../DEVELOPMENT_ARCHITECTURE.md)
- [平台架构](PLATFORM_ARCHITECTURE.md)
- [完整文件地图](FILE_MAP.md)
- [接口与运行流程](INTERFACES_AND_FLOWS.md)
- [数据结构与算法](DATA_AND_ALGORITHMS.md)
- [Agent 任务导航](AGENT_TASK_MAP.md)

## 2026-11-16 设计提案与原型（非生产能力）

服务器原型 `docs/design/server-connection-prototype.js` 以 Shadow DOM/独立状态保护原有模块；最新修订移除独立服务器工作区及模块捕获拦截，只打开右侧文件面板。当前目录标签/下拉选择只改变根内缓存视图，不修改连接根或 monitor；目录边界匹配防相邻目录串统计，空目录与无缓存/错误区分。updatePanelBoundary 测量原主内容区左缘，窗口 resize 与 ResizeObserver 跟随公司栏宽度，普通和放大面板都不覆盖左栏；网页全屏已移除。epoch 拒绝迟到任务，完整任务后才发布代际；缓存按协议/服务器/账号/根隔离，同来源重连复用，严格合成样本可持久化，自填配置只留内存。离线 DOM 检查覆盖目录、边界、来源、缓存与异常；真实浏览器视觉仍待验。生产 cursor 与代际同提交的原因及故障矩阵见[设计 §11—12](../SERVER_CONNECTION_AND_CACHE_DESIGN.md)。

macOS 单实例插件 2.4.3 按 Bundle ID 在系统临时目录寻址，跨 HOME 共享。烟测仅检查套接字目录项；连接可能激活现有窗口，删除可能破坏正在运行的实例。回归见 `tests/test_tauri_public_preview_smoke.py`。

## 2026-12-15 收口原因与守护

| 位置 | 原因 / 不变量 | 守护 |
|---|---|---|
| `projections/costs.py::project_reference_rows` | 保存的 `invoice_status` 是旧快照，若优先读取会与当前数量、工作簿矛盾；必须现算。 | `test_cost_reference_status_is_recomputed_from_current_quantities` |
| `projections/cost_analysis.py::_invoice_reference_summary` | 页面按白空折叠后的哈希分组而工作簿曾按原样分组，同一状态键被两行套用；两侧必须用同一规范化分组元组。 | `test_workbook_reference_groups_internal_whitespace_variants_like_page` |
| `api/routes/*.py`、`services/invoice_list.py`、`pyproject.toml` | 边界 HTTP 异常按现场用 `from None` 截断或保留 `from exc`（`api/routes/system.py` 500 兜底保留 `from exc` 防吞根因）；`invoice_list.py` 收窄解析异常捕获；5 个核心服务模块的 `mypy` 必须开启 `check_untyped_defs = true`，避免未标返回类型的函数体被静默跳过。 | `ruff check src tests scripts`（E9/F/E7/B/E4/I）+ `.venv/bin/mypy` |
| `invoicing_staging.py` 的分卷、`storage()` 与 `DraftDesk.vue` | 2 MiB 裁剪前必须在内存中先校验裁剪后活动文件 ≤2 MiB 并预规划所有分卷，随后按根目录 `expected_identity` 与 junction 检查建目录写卷并逐卷读回（失败仅回滚本次新建卷），防止写出脏卷或跨链接越界；历史卷仅允许终态 `draft_revision == 3` 且校验与活动记录重叠内容完全一致；`storage()` 对符号链接/非普通文件 fail-closed 拒读；前端写入/确认解锁后须刷新容量条并区分 `warning`/`blocked`（`role="alert"`）及不可自动分卷文件。 | `test_invoicing_workflow.py`（分卷、预检无脏盘、非终态/符号链接拒绝）、`invoicing-drafts.spec.ts` |
| `tax_kb.py::_company_notes_store`、`storage/tax_kb_notes.py`、`api/routes/tax_kb.py` | 公司笔记必须拦截只读服务器来源（`company_views.require_local_source` → `409 TAX_KB_COMPANY_SOURCE_READONLY`）、按规范目录缓存共享 `RLock` 防并发 CAS 失效、回收站失败拒降级永久 `unlink()`（`409 TAX_KB_NOTE_TRASH_UNAVAILABLE`）、在 `exists()` 前检查悬空及祖先符号链接、拒空串 `company_id=""`（防绕过全局零 PII）、写接口拒 JSON 重复键（400）、支持可选 `DELETE ?revision=` CAS，且 `pin_related_docs` 延迟至持久写入成功后执行；全局笔记零 PII 校验绝不放宽。 | `test_tax_kb_notes.py`（隔离、只读来源、共享锁、禁永久删除、悬空链接、重复键、DELETE CAS、延迟 pin） |
| `tax_kb.py::company_matches`、`company_registry.py`、`company_detection.py` | 地区码（ASCII 6 位数字字符串）、会计准则、行业在创建/检测预校验（建目录前）/更新/读回全链路拒收非字符串与控制字符；本地匹配仅按精确地区码 + 本省 `XX0000` + 全国 `000000` 与字面文档标签命中，缺项如实列 `unavailable_dimensions`，不做推断。 | `test_tax_kb.py`（三字段匹配、市级回退省码、非字符串/全角数字拒收） |
| `frontend/src/components/invoicing/DraftPlan.vue` | 电税 `credit_quota` 仅只读参考，不进 `PlanRequest`；重载前清旧值、卸载递增轮次防晚到覆写、非本期加 `.overview-notice--warn`、遇 `ETAX_RECOVERY_REQUIRED` 给独立提醒。 | `frontend/tests/invoicing-drafts.spec.ts` |
| `frontend/src/styles.css` 与 `prototype.css` 的 `animal-island` 令牌 | 原 `--ws-accent-ink` 与 `--ws-primary-ink` 浅米色配主色实测对比度约 3.16:1，未达 WCAG 4.5:1；两处均改为 `#10111a`（5.68:1）后五外观含满载抽屉主按钮断言通过。 | `cost_v2_e2e.mjs::assertDecorativeSkinSemantics` |
| `web/static/skins/{ink-pulse,animal-island}/skin.css` | 经典裸元素（`button`/`.btn`/`.panel`/`.banner`/`input`/`select`/`textarea`/`.tabs`/`.tab`/`.shell` 等）若不加 `:where(body:not([data-page="workspace"]))` 零特异度隔离，会在工作区与 `WsModal` 中压死语义态规则或将桌面高度撑出 28–30px；严禁用 `:not(...)` 叠高通用规则特异度。`animal-island` 经典首页 `.watch-dir-history__label` 须用深棕 `#5a3b24` 保对比度。 | `cost_v2_e2e.mjs`、`wave4_native_skins_e2e.mjs`、`classic_home_e2e.mjs` 与视觉 QA |
| 两款皮肤的工作区背景与欢迎卡 | 经典品牌最小宽度会撑满 72px 导航栏。工作区将底纹放在独立背景层，卡角禁止命中，避免遮住文字或抢占点击。成本标题须检查可见的 `.module-context h2`，缓存的公司详情标题可能隐藏。 | `cost_v2_e2e.mjs`、`wave4_native_skins_e2e.mjs` |
| `frontend/src/costWorkbench.css`、`CostCart.vue` | 390px 窄屏抽屉必须 `100vw` 满宽、模板/文件字段单列垂直堆叠、6 列拆票表有界横滚并配滑屏提示，避免表单与数据列截断溢出。 | `cost_v2_e2e.mjs` 390×844 满载 `cart-mobile` 与视觉 QA |
| `frontend/src/stores/taxKb.ts`、`TaxKnowledgeBase.vue`、`TaxKbNoteEditorModal.vue` | `useTaxKbStore` 多实例挂载若靠单一全局 `notesCompanyId` 会导致切视图/切公司串域或错写公司隐私到全局；所有笔记动作显式传 `noteCompanyId`、切换即递增轮次清旧列表、编辑弹窗打开时快照 `draftCompanyId`（漂移即锁存）、服务器只读/缺失目录禁写。 | `frontend/tests/tax-kb.spec.ts` |
| `src/invoice_hub/invoicing/templates.py` | 三类辅助模板与原双模板均须在单元格写入前拒绝 Excel 公式前缀（`= + - @ \t \r` 及去前导空白 `=`）并显式设 `cell.data_type = "s"`；`fill_template` 必须将 `all_text` 透传给 `_verify_round_trip`（始终拒 `data_type == "f"`，全文本模式校验 `data_type == "s"` 与 `@`）；正则加 `re.ASCII`、日期用 `datetime.strptime` 校验真实日历、金额拒 `Decimal("-0.00")`。 | `tests/test_invoicing_templates.py` |

## 2026-12-16 税务三源补齐与低门槛交互不变量

| 位置 | 原因 / 不变量 | 守护 |
|---|---|---|
| `services/tax_kb_providers.py::ZNHD_PROVINCES`、`resolve_province_for_region` | 12366 月度办税日历实测要求官方 `provinces.json` 的 9 位 `ssjg` 编码（如江苏 `132000000`），旧 11 位编码会静默返回空列表；地市 6 位码须自动回退至所属省级编码，返回项按当月截止征期优先于跨年常年事项排序。 | `test_fgk_online_search_clean_arc_cont_parse_local_scope_and_9digit_calendar` |
| `services/tax_kb_providers.py::_search_fgk`、`parse_html` | 总局法规库 `search5` 须传单栏目 `column=政策法规`（逗号拼接会被服务端忽略并混入新闻）；仅允许对精确白名单主机的 `http://` 链接升级为 `https://` 并再过 `validate_url()`；详情页优先取 `<meta name="ArticleTitle">` 与 `<div class="arc_cont">` 滤除网站导航/登录杂项。 | `test_fgk_online_search_clean_arc_cont_parse_local_scope_and_9digit_calendar` |
| `services/tax_kb.py::search`、`frontend/src/stores/taxKb.ts` | `scope="local"` 即使在 `online_enabled=True` 时也绝不触发上游网络请求；前端 `loadStatus` / `search` / `loadCalendar` 均校验返回体核心形状，避免起始页挂载日历卡在精简桩测试中崩溃。 | `test_tax_kb.py`、`frontend/tests/tax-kb.spec.ts`、`frontend/tests/app.spec.ts` |
| `TaxKbReader.vue`、`frontend/src/prototype.css` | `includeFullContext` 默认开启使普通用户免配置 MCP 即可一键复制完整政策原文提问（同时保留 `doc_id` 与 MCP 提示）；`.tax-kb-shell` 与 `.tax-kb-reader` 必须声明 `grid-template-columns: minmax(0, 1fr)` 且长状态徽标允许折行，防止 390px 隐式轨道被长徽标撑出视口右边界；`.tax-kb-md__block` 移除背景色慢过渡避免深浅切换捕获低对比中间帧。 | `frontend/tests/tax-kb.spec.ts`、`wave0_sources_taxkb_e2e.mjs` 右边界溢出断言与视觉 QA |
