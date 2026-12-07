# 设置中心信息架构、去噪标准与后续模块设置规划

> **文档状态**：2026-12-01 定稿，2026-12-02 增补第 5 节「关于与更新」升级与诊断脱敏蓝图（`WS-14`），2026-12-07 随 `TAX-01` K1 前端在「连接与识别」增补 `#tax-kb` 税务知识库（扩展至 **4 组 14 项**；#sources 亦接入两步 `settings/preview` + SFTP 凭据与状态组件）。本文档第 1—3 节记录已落地的设置中心去代码块化标准与全量汇集现状；第 4—6 节为面向后续版本新模块与体验升级的设置规划蓝图（**未实现部分**随对应功能里程碑按需启用，现状一律以源码、测试与 [实现状态](../IMPLEMENTATION_STATUS.md) 为准）。

- 相关入口：[未来工作总览](PRODUCT_BACKLOG.md) · [页面规则](architecture/rules/WEB_UI.md) · [工作区前端设计标准](design/WORKSPACE_UI_STANDARD.md) · [文件地图](architecture/FILE_MAP.md)

---

## 1. 设计目标与去代码块化 UI 硬标准

早期经典 `/settings` 偏运维诊断视角，顶部堆放大量等宽路径墙、内部 JSON/SQLite 文件名、英文运行态枚举和原始 `<pre>` 文本，普通用户在修改常用配置时会感到杂乱且难找入口。原生 Vue 设置中心（`/workspace/settings`，[WorkspaceSettings.vue](../frontend/src/components/WorkspaceSettings.vue)）统一执行以下约束：

1. **控件优先**：打开任一设置分类，首屏直接展示可操作的开关、选择器、输入框或明确的用户排障按钮，禁止在控件上方重复铺设只读汇总 `<dl class="settings-kv">` 状态表。
2. **去代码块化**：普通设置主视区禁止暴露 `<code>`、`<pre>`、英文内部枚举（如 `not_running`、`STARTUP_SYNC`、`ready · background`）、档案哈希（`active_target_id`）、内部文件名（`preferences.json`、`server_state.json`、`processed_files.json`、`manual_overrides.json`）与开发者打包提示。
3. **技术细节默认折叠**：确需保留给排障/支持使用的字段（产物文件全路径、监控进程 PID/锁文件/停止标记/日志路径、本机回环地址与档案 ID、原始诊断摘要 `<pre>`、构建 Build ID 与 API 契约版本）统一收进默认折叠的 `<details class="settings-details">` 披露区。
4. **中文可读、草稿安全**：所有运行态、触发方式、列名称与错误提示均为清晰中文；全部 14 个面板通过 `v-show` 保活并内置脏草稿守卫，跨分类切换与后台 SSE 刷新不得覆盖未保存输入。
5. **诚实能力门控**：尚未实现的新模块不在设置页侧栏放置灰掉的“敬请期待”假开关，仅在本文档与 Backlog 预留分组与设计槽位，功能落地时平滑接入。

---

## 2. 四级作用域与持久化存储边界

设置中心必须严格守护 [AGENTS.md](../AGENTS.md) 与 [页面规则](architecture/rules/WEB_UI.md) 的多公司隔离红线，所有可配置项按作用域清晰分层：

| 作用域 | 存储位置 | 典型配置 | 隔离规则 |
|---|---|---|---|
| **全局业务与运行配置（`global`）** | `config/app.local.json`、`runtime/local_state/*`、`runtime/.ocr-secrets.json` | 活动监控目录、单据出库目录与默认值、标签定义、OCR 服务配置、服务器来源与单源缓存配额、皮肤与应用图标、交互偏好、临时识别上限 | 全局唯一生效，不随公司切换；密钥仅写本机受保护文件，绝不进入诊断支持包或提交树 |
| **浏览器端界面偏好（`device_ui`）** | 浏览器 `localStorage`（`invoicehub.workspace.v1`） | 底部常驻横向滚动条开关、各目录发票隐藏列、左侧栏宽度与置顶项 | 纯界面展示偏好，丢失不影响任何业务金额；在「界面与偏好」提供统一开关与一键恢复 |
| **公司配置总览（`company_index`）** | 只读聚合自 `/api/v1/companies` | 各公司监控状态、纳税人身份完善度、文件夹可用性与目录就绪数 + 快捷直达入口 | **严禁跨公司写入或静默切换 `watch_dir`**；仅做状态总览与一键跳转至目标公司的档案/成本/做账设置 |
| **公司独立配置（`company`）** | 各自公司资料夹内受保护文件（如 `成本开票状态.json`、做账/成本规则文件） | 公司名称/路径/目录映射/纳税人身份生效期、成本 V2 定价/库存/品目/服务成本规则、做账科目映射/银行版式/凭证导出模板、项目归属、B8 手工税务记录 | 必须留在单家公司作用域内编辑，不扁平化进全局设置 |

---

## 3. 当前已汇集全景（4 组 13 项，已实现）

| 分组 | 分类（Hash） | 对应组件 / 后端契约 | 主要可设置内容 |
|---|---|---|---|
| **常规与界面** | 概览（`#overview`） | `WorkspaceSettings.vue` | 中文运行摘要卡片（当前监控目录、后台监控、公司与服务器数、OCR 与版本），一键跳转修改 |
| | 外观与图标（`#appearance`） | `SettingsAppearancePanel.vue`（`/api/v1/app-icon`、`/api/v1/skins*`） | 4 款应用图标、深浅色与皮肤包切换、原生 `WsModal` ZIP 皮肤导入/替换、恢复模式提示 |
| | 界面与偏好（`#preferences`） | `SettingsPreferencesPanel.vue`（`/api/v1/preferences` + `stores/workspace.ts`） | 底部常驻横向滚动条、长路径显示、成本页默认行数、隐藏列表列与侧栏布局恢复、重复单据处理、系统关闭方式、下次启动方式、打印弹窗许可、自动检查更新 |
| **业务与数据** | 发票目录（`#paths`） | `SettingsPathsPanel.vue`（`/api/v1/settings*`） | 当前活动发票目录选择/检查/保存、最近目录管理、发票文件一键规范重命名；汇总产物路径折叠查看 |
| | 标签管理（`#tags`） | `InvoiceTagsEditor.vue`（`/api/v1/invoice-tags`） | 全局发票标签的颜色、名称、业务含义维护与使用计数刷新 |
| | 单据设置（`#documents`） | `SettingsDocumentsPanel.vue`（`/api/v1/documents/*`） | 出库发票目录选择/历史管理、入库单与出库单默认填写字段 |
| | 临时识别（`#temporary`） | `SettingsTemporaryPanel.vue`（`/api/v1/temporary-recognition/settings`） | 每批文件上限（1—50）、识别完成后自动打开结果开关 |
| | 公司配置总览（`#companies`） | `SettingsCompaniesPanel.vue`（`stores/companies.ts`） | 已登记公司只读状态一览、添加公司资料夹、一键直达单家公司的「公司档案与目录 / 成本 V2 规则 / 做账与凭证模板」 |
| **连接与识别** | OCR 识别（`#ocr`） | `SettingsOcrPanel.vue`（`/api/v1/ocr/settings` + `preferences.ocr_candidate_dir`） | 完整原生编辑：服务模式（停用/PaddleOCR 官方 API/自建服务）、服务地址、超时（3—120 秒）、Access Token 录入与清除、云端隐私确认、按公司勾选启用云端 OCR、OCR 默认候选目录、打开日志与单文件识别页 |
| | 服务器与缓存（`#sources`） | `SettingsSourcesPanel.vue`（`/api/v1/sources*`） | 添加/移除挂载共享与 SFTP 来源、SSH 主机指纹核对信任、单源离线缓存上限（64 MiB—10 GiB）、关联公司与资料角色绑定、一键清空离线缓存 |
| **系统与关于** | 运行与监控（`#runtime`） | `SettingsRuntimePanel.vue` + `ShutdownDialog.vue`（`/api/v1/bridge/*`、`/api/v1/server/shutdown`） | 本地服务与独立监控中文状态、监控启停/重新汇总/打开日志与运行目录、关闭本系统；PID/锁文件/停止标记/触发方式折叠查看 |
| | 诊断与支持（`#diagnostics`） | `SettingsDiagnosticsPanel.vue`（`/api/v1/diagnostics/*`） | 配置健康检查、导出脱敏支持包、复制诊断摘要、系统浏览器打开 `/backend`；内部路径与原始摘要文本折叠查看 |
| | 关于与更新（`#about`） | `SettingsAboutPanel.vue`（`/api/v1/about*`、`/api/v1/update/*`） | 版本与平台、官网/GitHub/更新日志/反馈弹窗、手工检查更新与 macOS/Tauri 委托安装；构建技术详情默认折叠 |

---

## 4. 后续新模块与新功能的设置蓝图（未实现，按路线预留）

按 [PRODUCT_BACKLOG.md](PRODUCT_BACKLOG.md#next-delivery) 已确认的 `1 → 6 → 3 → 2 → 4 || 5` 推进顺序，提前明确各后续模块在设置中心的落位、作用域与持久化边界，确保新功能落地时不破坏现有清爽结构：

| 路线顺位 / 编号 | 规划模块与设计真值 | 设置归属分组 & 作用域 | 规划可配置内容 |
|---|---|---|---|
| **第 1 优先**<br>`COST-08`（`v1.1.0`） | 成本分析 V2「库存与开票」核销（[COST_ANALYSIS_V2_DESIGN.md](COST_ANALYSIS_V2_DESIGN.md)） | 业务与数据 › 公司配置总览（**公司级**） | 核销口径、差异标红/卖超已阅确认与单公司成本规则继续归属公司成本页；全局「公司配置总览」仅按需补充是否已建账/启用状态指示，不在全局做一刀切覆盖。 |
| **第 2 优先**<br>`WS-14`（`v1.1.0`） | 「关于与更新」分组信息架构升级、离线更新日志/隐私/致谢弹窗与诊断支持包真实脱敏（见本文档 [第 5 节](#ws-14-about-design)） | 系统与关于 › **关于与更新** / **诊断与支持**（`global`） | ① 更新卡片就近提供「检查更新」「更新日志（`vX.Y.Z >` 离线弹窗）」「自动检查更新」开关（不加静默自动安装）；<br>② 官网（默认打开内置离线 `/website/`，同时展示在线域名 `lyc1126.github.io/InvoiceHub`）与开发者（`手冻僵的Fallen` → GitHub 主页）；<br>③ 「报告问题」「功能建议」分流入口与「导出诊断报告」直达（补齐支持包真实路径与敏感字段遮盖，并附分享前自查提示）；<br>④ 「隐私政策」与「致谢」应用内离线弹窗直看（同步补全中文隐私说明、入包清单与 Tauri/Rust 第三方清单）。 |
| **第 3 优先**<br>`WS-08` / `WS-09` / `ENG-09`（`v1.1+`） | 服务器链接深化与增量缓存治理（[SERVER_CONNECTION_AND_CACHE_DESIGN.md](SERVER_CONNECTION_AND_CACHE_DESIGN.md#12-各模块关联服务器资料的接入边界)） | 连接与识别 › **服务器与缓存**（`global`） | ① **系统凭据库安全引用**（突破仅 SSH Agent 限制，只存凭据标识不落明文密码）；<br>② **跨模块来源绑定开关**（按绑定声明是否向账簿/成本/单据/做账只读接入远端代际，未就绪模块显式标注“未接入”）；<br>③ **本机解析缓存与历史代际容量策略**（如开放调整保留代际数与缓存上限，继续遵守绝不删改源发票与人工修订的红线）；<br>④ 远程可靠变更游标状态与手工强制全量核对。 |
| **第 4 优先**<br>`AGENT-01` / `02` / `04`（`v1.1+` / `v1.2`） | Agent 与 MCP 本地网关接入（[AGENT_ACCESS_DESIGN.md](AGENT_ACCESS_DESIGN.md#56-灵活控制模型建议只读阶段先落地)） | 连接与识别 › 新增 **Agent 与 MCP**（`global`） | ① **MCP 网关总开关、本机 Socket 状态与配对令牌管理**（吊销/重签）；<br>② **一键适配器管理**：展示检测到的客户端（WorkBuddy → Codex → Claude Code），提供 dry-run 差异预览、备份并接入、一键移除与备份还原；<br>③ **三层灵活控制模型**：配对初始预设（只看汇总 / 只读脱敏 / 只读完整）、询问卡片默认超时（默认 10 分钟，超时拒绝）、按 Agent 维度的规则表（谁 × 看哪里 × 看什么 × 看多细 + 有效期）与“权限模拟”只读预览；<br>④ **脱敏与用量红线**：默认隐藏字段（税号/对方名称/备注/票面预览）、单次行数与每日调用上限；<br>⑤ **审批与审计日志**：只记摘要与写差异、不记录完整票面，可选择是否纳入支持包。 |
| **第 4–5 优先**<br>`AUTO-01`–`04`、`INVOICE_BUSINESS_LAYER`（`v1.2+`） | 自动化工作台、开票业务层与财税成长体系（[自动化设计](AUTOMATION_WORKFLOWS_AND_SPECIALIZATION_DESIGN.md#43-面向财会小白学生与初学者的渐进式成长体系入门--中级实务--cpa-级严谨度)、[开票规则层](INVOICE_BUSINESS_LAYER_DESIGN.md)） | 连接与识别 › 新增 **自动化与带教**（`global`）<br>+ **公司档案扩展**（`company`） | **全局设置**：<br>① **三层教学解释卡默认深度**（入门白话 / 中级实务 / CPA 原文溯源）；<br>② **全脱敏内置合成演练沙箱**一键开启/关闭（独立零风险演练公司，不混入真实公司统计）；<br>③ **开票业务层与官方模板通道**：蓝字前置门禁开关策略、官方批量开票/明细导入 Excel 模板目录；<br>④ **电税防御性只读取数策略**：采集限流与 DOM 改版熔断阈值（硬约束：永不提供自动申报或静默提交开关）。<br>**公司设置扩展**：在 `CompanySettings.vue` 新增显式 `accounting_standard`（小企业会计准则 / 企业会计准则，未设标未知不猜）、行业分类与省级地区码。 |
| **第 5 优先**<br>`TAX-01` / `TAX-02`、D0–D5（`v1.2+`） | 双核税务工作台与公开知识库（[知识库与 MCP 设计](TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md#41-联网检索防-ssrf-白名单与有界缓存机制)、[税务工作台设计](TAX_WORKBENCH_DESIGN.md#31-入口布局和动效)） | 常规与界面 › **界面与偏好**（`global`）<br>+ 连接与识别 › 新增 **税务知识库**（`global`） | **界面与偏好（D1 阶段）**：<br>① **税费计算器入口位置**（`tax_calculator_placement`: 界面内悬浮 vs 首页置顶栏，互斥保存于 `preferences.json`，附「重置悬浮位置」清除 `tax_calculator_anchor`）。<br>**税务知识库与规则包（Phase K1–K3）**：<br>② **联网模式与有界离线缓存管理**（`runtime/local_state/tax_kb/cache.sqlite`）：联网源偏好（官方白名单直连 / 可选轻量索引）、缓存容量上限调整（16–256 MiB，默认 64 MiB）、已用空间与钉选篇数查看、一键清理未钉选缓存；<br>③ **检索与展示偏好**：默认优先地区码（全国 + 指定省市）、已废止条文默认折叠开关；<br>④ **MCP L0 税务知识与脱敏画像暴露开关**（遵循零幻觉与严禁 LLM 口算税额铁律）。 |
| **第 5 优先**<br>`BK-01` / `FEEDBACK-01`（`v1.2+`） | 凭证导出与公网反馈收口（[FEEDBACK_DESIGN.md](FEEDBACK_DESIGN.md)） | 业务与数据 / 系统与关于 | 凭证默认导出格式与默认制单人偏好；若后续启用公网反馈中转，仅在「关于与更新」的反馈入口内管理持久回执记录与隐私确认，不另增复杂面板。 |

---

<a id="ws-14-about-design"></a>

## 5. 「关于与更新」页面升级与诊断脱敏实现档案（`WS-14`，2026-12-03 已接入开发分支）

> 2026-12-02 结合 Vibe Island「关于」页信息组织与本仓库现状实测核对后确认（[WS-14](PRODUCT_BACKLOG.md#ws-14)），2026-12-03 已在 `codex/ws-14-about-and-redaction` 完成前后端与打包白名单落地，双平台正式打包成品验收待后续统一执行。

### 5.1 现状缺口与学习取舍

当前 [SettingsAboutPanel.vue](../frontend/src/components/SettingsAboutPanel.vue) 已完成去代码块化与基本外链/更新检查，但对照成熟桌面工具的「关于」体验存在五处实测缺口：

1. **信息零散与离线不可读**：更新日志仅跳 GitHub 外链（离线或访问受阻时打不开）；「自动检查更新」藏在「界面与偏好」而非更新卡片；「报告问题」与「功能建议」混在单一按钮内。
2. **开发者与官网归属不清晰**：页面未展示开发者署名与主页，官网入口未明确体现离线内置站点与在线域名的关系。
3. **诊断支持包“名脱敏实未脱敏”**：[diagnostics.py](../src/invoice_hub/services/diagnostics.py) 虽已排除源发票文件与投影表（`contains_source_invoices: false`、`contains_projection_files: false`），但仍将原始本机路径（含系统用户名、公司资料夹名称）与原始日志尾部直接写入支持包，且缺少“分享前请自查内容”的坦诚提醒。
4. **隐私政策缺应用内展示与打包**：根目录英文 [PRIVACY.md](../PRIVACY.md) 尚未列入 [build_core.py](../src/invoice_hub/release/build_core.py) 的 `INCLUDE_FILES`，也未在软件内离线展示。
5. **致谢清单陈旧且无应用内视图**：[THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) 头部版本仍停留在 `0.3.0-alpha.2` 且缺少 Tauri 2 / Rust 依赖项，应用内未提供致谢阅读入口。

**明确不照搬的项目（坚守本仓库边界）**：

| Vibe Island 原项 | InvoiceHub 决策 | 原因与红线依据 |
|---|---|---|
| 自动安装更新（静默下载安装） | **不纳入** | 违反 [UPDATE_SYSTEM.md](release/UPDATE_SYSTEM.md) 与 [页面规则](architecture/rules/WEB_UI.md)“更新由用户决定，绝不静默下载或安装”；财税作业期间静默重启风险高，保持仅提示左栏 `↑` 徽标由用户手动确认安装。 |
| 帮助改进（产品遥测开关） | **不纳入** | 违反 [PRIVACY.md](../PRIVACY.md) 与第一性原则“零产品遥测、零埋点”。 |
| 让你的 AI 来写 — 复制提示词 | **本轮不纳入** | 2026-12-02 用户明确暂不纳入；后续若在 `AGENT-01/02` 阶段需要再单独评估。 |
| 加入社区 / 商业使用条款 | **不纳入** | 当前无常驻社区群；开源授权以 `LICENSE`（`AGPL-3.0-or-later`）与 `NOTICE` 覆盖，归入「致谢与开源许可」即可。 |

### 5.2 目标分组结构与交互规格（9 项内容全量落位）

延续第 1 节去代码块化与 [工作区前端设计标准](design/WORKSPACE_UI_STANDARD.md)，将 `#about` 升级为 4 张结构化分组卡片 + 底部默认折叠的「技术详情」：

| 分组卡片 | 行项 | 展示与交互规格（已确认口径） |
|---|---|---|
| **1. 更新与日志** | **检查更新** | 按钮/可点击行，调用 `POST /api/v1/update/check`（`force: true`）；就地展示中文状态，发现新版时展开版本号、发布时间、大小、SHA-256 及「前往下载」「安装更新」按钮，并实时同步左栏 `↑` 徽标。 |
| | **更新日志** | 副标题“重新查看此版本的更新内容”，右侧显示当前版本徽标（如 `v1.0.0 >`）；点击在应用内 `WsModal` **离线展示当前版本用户向更新要点**，弹窗底部提供「在 GitHub 查看完整变更记录 ↗」外链（走后端白名单外链接口）。 |
| | **自动检查更新** | 行内开关（双向同步 `preferences.auto_check_updates`），副标题明确：“关闭后，仅在你手动点击「检查更新」时才查找新版本；仅读取公开版本信息，绝不静默下载或安装”。（「界面与偏好」保留同源或改为指向此处，避免两处口径漂移。） |
| **2. 官网与开发者** | **官网** | 右侧显示 `lyc1126.github.io/InvoiceHub ↗`（带离线优先提示）；点击默认调用 `POST /api/v1/settings/open-local-page`（`page: "website"`）在系统默认浏览器打开内嵌离线官网 `/website/`（不强依赖网络），并可在行内次级链接或官网页内访问在线域名 `https://lyc1126.github.io/InvoiceHub/`。 |
| | **开发者** | 右侧显示 `手冻僵的Fallen ↗`；点击经后端白名单外链接口（`POST /api/v1/about/links/developer`）在系统默认浏览器打开固定主页 `https://github.com/lyc1126`（署名与链接统一维护在 `src/invoice_hub/version.py`，禁止前端硬编码外部 URL）。 |
| **3. 反馈与诊断** | **报告问题** | 右侧显示 `>`；点击打开既有 [FeedbackDialog.vue](../frontend/src/components/FeedbackDialog.vue) 并预选 `kind = "bug"`，完整保留预览、公开确认与无中转降级（复制脱敏环境 + 跳转公开 GitHub Issue）。 |
| | **功能建议** | 右侧显示 `GitHub ↗` 或 `>`；点击打开 `FeedbackDialog.vue` 并预选 `kind = "feature"`（延续 `FEEDBACK-01` 方案 A 降级跳转 GitHub Issue，未来启用公网中转后无缝复用）。 |
| | **导出诊断报告** | 点击直接调用 `POST /api/v1/diagnostics/support-package` 导出脱敏支持包，结果反馈与「诊断与支持」面板保持一致；**卡片下方固定展示坦诚说明**：“包含系统信息和诊断日志。部分路径和已识别的敏感字段会被遮盖；仍可能保留少量事件或命令片段。分享前请检查内容。” |
| **4. 隐私与致谢** | **隐私政策** | 右侧显示 `>`；点击在应用内 `WsModal` **离线阅读中文隐私说明**（涵盖本地优先与数据主权、零遥测、OCR 云端显式按公司授权、更新元数据请求、反馈公开确认与诊断包脱敏边界），弹窗底部提供公开仓库 `PRIVACY.md` 外链。 |
| | **致谢** | 右侧显示核心开源栈摘要（如 `Vue, FastAPI, Tauri, PyMuPDF… >`）；点击在应用内 `WsModal` **离线浏览分类致谢清单**（项目 `AGPL-3.0-or-later` 与 `NOTICE` 数据权声明 + Python 后端 / Vue 前端 / Tauri & Rust 宿主 / OFD 预览组件 / 字体与图标，含版本、许可证与上游链接）。 |
| **5. 底部折叠区** | **技术详情** | 维持现有默认折叠 `<details class="settings-details">`：平台与架构、包类型、Package ID、核心 Build ID、API 契约，不平铺到主视区。 |

### 5.3 后端、诊断脱敏与打包契约边界

1. **纯本地只读与固定外链白名单**：
   - `GET /api/v1/about` 及新增离线阅读只读端点（或随 `about` / 按需端点 `/api/v1/about/release-notes`、`/api/v1/about/privacy`、`/api/v1/about/acknowledgements`）严禁发起任何网络请求。
   - `POST /api/v1/about/links/{link_key}` 继续坚持后端固定白名单字典（可扩展 `developer`、`website_online`、`privacy`、`notices`），绝不接受客户端传入任意 URL。
2. **诊断支持包真实脱敏管道（`services/diagnostics.py`）**：
   - 保持现有排除红线（绝不包含源发票文件、普通/成本投影 CSV/XLSX/JSON、OCR 密钥文件、反馈回执 receipt 与 Host RPC token）。
   - 对写入支持包的 `diagnostic_summary.*`、`config_health.json`、`events_tail.json` 与 `logs/*.txt` 尾部执行确定性遮盖：
     - **路径与身份遮盖**：系统用户主目录前缀替换为 `<HOME>`、应用根目录替换为 `<APP_ROOT>`、当前操作系统用户名替换为 `<USER>`；活动监控目录、出库目录及已登记公司资料夹目录名替换为稳定短占位（如 `<WATCH_DIR>`、`<OUTBOUND_DIR>`、`<COMPANY_DIR_#1>`），保留相对层级与诊断可用性而不暴露真实用户名与客户公司名。
     - **敏感字段遮盖**：对日志与事件文本中的 Bearer/Access Token、授权头、Cookie、邮箱、手机号、18 位税号样式串、银行账号样式串与密钥字段统一替换为 `[REDACTED:<TYPE>]`。
     - **显式清单声明**：支持包 `manifest.json` 增补 `redaction_applied: true`、`redaction_version`、`redacted_categories` 与 `share_review_notice`（提醒用户分享前自行复核残留片段）；本机「诊断与支持」折叠区查看个人路径与“导出对外分享支持包”的脱敏输出职责分离，互不混淆。
3. **文档真值与正式包离线可读同步**：
   - 将根目录 `PRIVACY.md`（同步中英内容，覆盖当前 OCR/反馈/诊断/更新事实）与 `NOTICE` 纳入 [build_core.py](../src/invoice_hub/release/build_core.py) 的 `INCLUDE_FILES` 与双平台校验白名单。
   - 更新 [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) 版本标识并补全 `src-tauri/Cargo.toml` 锁定依赖，使应用内「致谢」直接同源读取或从同一清单生成，避免手工维护两份清单。
   - 为「更新日志」弹窗提供独立、精炼的**用户向版本更新要点**随包只读源（不把数千行工程提交细节 `CHANGELOG.md` 原文塞进面向普通用户的弹窗，完整开发日志继续通过底部外链查看）。

---

## 6. 未来设置中心工程演进机制（触发条件与扩展契约）

当前已扩展至 14 项分类并仍通过 `SETTINGS_GROUPS`（[settingsHelpers.ts](../frontend/src/settingsHelpers.ts)）分组维护，结构轻巧清晰。**当「连接与识别」组继续新增未来模块（例如 `AGENT-01` 与 `AUTO-01` 落地、总分类超过 15 项）时**，按以下轻量机制平滑升级，避免重新膨胀：

1. **声明式设置注册表（`frontend/src/settingsRegistry.ts`）**：
   - 将每个设置子面板抽象为标准描述符：`{ id, group, label, scope: 'global' | 'device_ui' | 'company_index', keywords: string[], capabilityKey?, component }`。
   - 新增模块只需在注册表追加一项并挂载独立 `Settings<Domain>Panel.vue`，无需手改侧栏循环与键盘导航逻辑。
2. **页内关键词快速筛选**：
   - 在侧栏顶部增加轻量筛选输入框（按中文标题、关键词与同义词如“缓存 / Token / 滚动条 / 快捷键 / 规则包”实时高亮或过滤分类），不引入重型全文索引依赖。
3. **统一草稿与能力守卫**：
   - 保持各分类 `v-show` 保活与脏状态守卫；任何依赖外部组件/特性开关的设置页通过 `capabilityKey` 判定是否展示，未发布或未开启能力的模块保持静默隐藏。
4. **持续去噪回归门禁**：
   - 保持 [settings.spec.ts](../frontend/tests/settings.spec.ts) 中的去噪结构断言：主设置区零 `<code>`、所有技术 `<dl class="settings-kv">` 与 `<pre>` 必须位于默认折叠的 `<details>` 内，防止后续迭代回潮。
