# 设置中心信息架构、去噪标准与后续模块设置规划

[文档导航](README.md) · [设置分类表](#sections) · [Agent 配对](AGENT_ACCESS_DESIGN.md#connect) · [关于与更新](#ws-14-about-design)

下表对应本地开发版。[实现状态](../IMPLEMENTATION_STATUS.md#agent-status)说明下载版、集成线与联调增量的区别。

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

<a id="sections"></a>

## 3. 开发版设置分类（4 组 15 项）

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
| | 服务器与缓存（`#sources`） | `SettingsSourcesPanel.vue`（`/api/v1/sources*`） | 挂载共享与 SFTP、主机指纹、凭据、缓存和来源绑定 |
| | 税务知识库（`#tax-kb`） | `SettingsTaxKbPanel.vue` | 联网策略、缓存配额和官方来源检测 |
| | Agent 与 MCP（`#agent`） | `SettingsAgentPanel.vue`、`stores/agents.ts` | 配对、客户端配置、规则、权限模拟与活动审计。[联调增量](AGENT_ACCESS_DESIGN.md#presets)另有预制任务与回执 |
| **系统与关于** | 运行与监控（`#runtime`） | `SettingsRuntimePanel.vue` + `ShutdownDialog.vue`（`/api/v1/bridge/*`、`/api/v1/server/shutdown`） | 本地服务与独立监控中文状态、监控启停/重新汇总/打开日志与运行目录、关闭本系统；PID/锁文件/停止标记/触发方式折叠查看 |
| | 诊断与支持（`#diagnostics`） | `SettingsDiagnosticsPanel.vue`（`/api/v1/diagnostics/*`） | 配置健康检查、导出脱敏支持包、复制诊断摘要、系统浏览器打开 `/backend`；内部路径与原始摘要文本折叠查看 |
| | 关于与更新（`#about`） | `SettingsAboutPanel.vue`（`/api/v1/about*`、`/api/v1/update/*`） | 版本与平台、官网/GitHub/更新日志/反馈弹窗、手工检查更新与 macOS/Tauri 委托安装；构建技术详情默认折叠 |

---

## 4. 设置归属与后续扩展

| 事项 | 归属与范围 |
|---|---|
| 成本核销、凭证模板、开票与税务测算 | 公司业务页维护各自配置，全局「公司配置总览」负责跳转 |
| 来源、税务知识库、外部客户端 | 复用[连接与识别](#sections)下的三个独立面板。配对按活动目录授权，授权卡与活动面板见[界面契约](architecture/INTERFACES_AND_FLOWS.md#agent-ui) |
| 反馈和诊断 | 使用「系统与关于」。公网反馈中转的启用范围见[反馈设计](FEEDBACK_DESIGN.md) |
| 后续扩展 | [辅助导入](PRODUCT_BACKLOG.md#agent-04)、完整政策引擎与演练沙箱按[开发顺序](PRODUCT_BACKLOG.md#next-delivery)评估，不预置不可用开关 |

---

<a id="ws-14-about-design"></a>

## 5. 「关于与更新」页面升级与诊断脱敏实现档案（`WS-14`，2026-12-03 已接入开发分支）

> 2026-12-02 结合 Vibe Island「关于」页信息组织与本仓库现状实测核对后确认（[WS-14](PRODUCT_BACKLOG.md#ws-14)），2026-12-03 已在 `codex/ws-14-about-and-redaction` 完成前后端与打包白名单落地，双平台正式打包成品验收待后续统一执行。

### 5.1 改造前的问题与设计取舍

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
| **2. 官网与开发者** | **官网** | 右侧显示 `fallenstudio.github.io/InvoiceHub ↗`（带离线优先提示）；点击默认调用 `POST /api/v1/settings/open-local-page`（`page: "website"`）在系统默认浏览器打开内嵌离线官网 `/website/`（不强依赖网络），并可在行内次级链接或官网页内访问在线域名 `https://fallenstudio.github.io/InvoiceHub/`。 |
| | **开发者** | 右侧显示 `手冻僵的Fallen ↗`；点击经后端白名单外链接口（`POST /api/v1/about/links/developer`）在系统默认浏览器打开固定主页 `https://github.com/FallenStudio`（署名与链接统一维护在 `src/invoice_hub/version.py`，禁止前端硬编码外部 URL）。 |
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

## 6. 设置注册与回归

- [settingsRegistry.ts](../frontend/src/settingsRegistry.ts) 定义分组、分类、作用域、关键词与可选能力标识。[settingsHelpers.ts](../frontend/src/settingsHelpers.ts) 复用同一注册表。
- [WorkspaceSettings.vue](../frontend/src/components/WorkspaceSettings.vue) 挂载各面板，按标题与关键词筛选，支持键盘导航并保留分类草稿。新增分类时同步注册项、面板与上表。
- [settings.spec.ts](../frontend/tests/settings.spec.ts) 检查主设置区无 `<code>`，技术详情仅放在默认折叠的 `<details>` 内。
