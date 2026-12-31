# InvoiceHub 开发架构与工程导航

[文档导航](README.md) · [架构图](#overview) · [目录职责](#folders) · [一次汇总的全过程](#pipeline) · [开发任务索引](architecture/AGENT_TASK_MAP.md#quick-lookup)

> **当前状态总览**（按日期的历史阶段演进已统一收拢至 [CHANGELOG.md](../CHANGELOG.md)，本页只描述当前架构与有效边界）
>
> - **工作区候选分支**　`codex/v1.2-ux-redesign` 从 N3 分出，尚未合入主线。首页个人待办在本机共享，日历与税费入口消费当前公司，独立监控归属由活动档案决定。总览将所选期间末月交给独立月度核对。一致性和电税界面分别依据资料完整性及暂存情况说明结果。详见[页面衔接](architecture/INTERFACES_AND_FLOWS.md#workspace-evidence)。
> - **版本与基线**　[版本源](../src/invoice_hub/version.py)为 `1.2.0 / stable`，公开下载仍为 v1.0.0。公开 main 源自脱敏根提交。本地开发主集成线为 `codex/n3-unified-integration`，由 N2 继续集成月度核对、银行凭证和税务 MCP。独立[发版准备](release/RELEASE_READINESS.md)只使用已提交快照。N2 为此前集成线（含 N0/N1/BE-P4-05/COST-09/BE-P4-06 前后端及 v1.2 收口），税务三源、TAX-02 联动及 TAX-03/04/05 已于 2026-12-18 本地合流，当前分支已合流抵扣维度修复与 Agent 预制任务。精确提交与未提交范围见[分支状态](BRANCH_STATUS.md)。
> - **共享业务核心**：Python/FastAPI `/api/v1` + 独立 monitor daemon + Vue 3 工作区（`frontend/` → `web/static/app/`，桌面默认进入 `/workspace/`，与经典 `/` 互切）+ 经典页面（单据、成本 v1、做账、OCR、一致性、设置）+ 独立产品官网（`/website/`）。
> - **已落地核心能力**：
>   - **资料放置与核对引导**　[工作区引导](architecture/INTERFACES_AND_FLOWS.md#folder-guide)复用公司映射、只读来源状态及账簿响应。前端说明读取范围与结果，不另行扫描或计算票面金额。
>   - **公司资料夹录入**　[登记预览](architecture/INTERFACES_AND_FLOWS.md#folder-preview)分开显示新目录匹配与已存映射。名称检测只统计可见格式，用户可按候选核对银行与抵扣月份。登记和设置保存仍由公司清单服务校验。
>   - **发票与提取底座**：PDF/OFD/XML 提取与成品油/电费等特定业务分类、同票家族纠偏、解析器版本感知自动重算、OFD 专用 Java 21 / OFDRW 渲染预览（[OFD 预览说明](OFD_PREVIEW.md)）、渐进分页读取（`storage/read_views.py`）、临时识别弹窗与勾选批量操作/原生回收站（[勾选工作流](architecture/AGENT_TASK_MAP.md#task-selection-workflow)）。
>   - **增量缓存、服务器只读来源与容量治理（WS-08/09、ENG-09）**：逐文件 SQLite 原始解析缓存（`storage/parse_cache.py`）、完整投影代际与兼容导出回执（`storage/generations.py`）、已挂载 SMB 共享与 SSH-Agent SFTP 只读来源（`services/sources.py` + `source_worker.py`）、以及代际/解析缓存/来源副本的 LRU 与活动租约安全回收（[设计文档](SERVER_CONNECTION_AND_CACHE_DESIGN.md) · [任务入口](architecture/AGENT_TASK_MAP.md#task-source-cache)）。
>   - **多公司工作区与做账（WS-01—07/10、BK-01、BUG-06）**：公司登记与六类标准子目录补建、项目全量人工归属与重命名、监控/非监控批量标签、进销存/往来/抵扣/同号勾稽与原始凭证缩略图墙、银行通用版式引擎（`bank/layouts.py`）、工资/社保确认计提与可编辑凭证草稿（服务品目与库存隔离）、默认软件无关的「通用凭证表」标准导出（`bank/export_profiles.py`）。
>   - **成本分析 V2（COST-01—06）**：公司级品目台账、6 类定价规则（加价率/目标毛利/固定加价/固定价/阶梯/人工市场参照）、新旧对照迁移、报价归档与内存 XLSX 导出、账面库存月末核对、货物/服务项目毛利与价格监控（[V2 设计](COST_ANALYSIS_V2_DESIGN.md)）。
>   - **本地开票草稿（AUTO-02，N2 前后端，含三类辅助模板与 2 MiB 分卷）**　[接口与流程](architecture/INTERFACES_AND_FLOWS.md#invoice-draft-flow)由公司成本视图和核准档案生成计划，读回和人工回采分阶段保存。最终确认与 COST-08 预估回执同写，实票由销项投影接管；`codex/v1.2-closure` 另补齐入账清册/批量查验/海关缴款书三类模板填充器、`credit_quota` 只读参考与 2 MiB 容量预警/原子预检历史分卷（已合流 N2）。
>   - **本地电税只读核对（AUTO-04，BE-P4-06 前后端已入 N2）**　[接口与流程](architecture/INTERFACES_AND_FLOWS.md#etax-flow)提供七类离线只读快照暂存、主体指纹防串数与身份切换 409 熔断、申报前逐栏分差（缺清单不冒零、异常凭证红灯阻断且仅查 TAX-01 本地缓存）与申报后回执零写预演/确认回写；永久不做自动申报、浏览器自动采集或 MCP 写工具。
>   - **OCR（OCR-01）与产品反馈（FEEDBACK-01）**：默认关闭本地重型 OCR，支持用户按需配置 PaddleOCR 官方 API（独立密钥文件 + 云端隐私确认 + 按公司授权）或自建 PaddleOCR 服务，覆盖单文件识别与社保截图解析；应用内建议与反馈代码已接入，中转服务待部署决策（[反馈设计](FEEDBACK_DESIGN.md)）。
>   - **桌面宿主与自动化门禁（Tauri 2、ENG-05/10）**：固定 `127.0.0.1:8766` 宿主所有权握手、旧 InvoiceHub 端口冲突引导恢复、桌面窗口创建失败转默认浏览器兜底、Linux Playwright 合成浏览器回归（[浏览器回归说明](BROWSER_E2E.md) · [启动排障](STARTUP_TROUBLESHOOTING.md)）。
> - **开发增量**　[实现状态](../IMPLEMENTATION_STATUS.md)区分公开版本和开发线。下列来源绑定、Agent 网关、税务知识库和单票模板均属开发增量。完整税务政策引擎 D0–D5 仍为设计，B8 仅含手工记录与显式假设测算。

**阅读范围**　[版本源](../src/invoice_hub/version.py)为 `1.2.0 / stable`，公开下载仍为 v1.0.0。本页同时说明本地开发功能。[实现状态](../IMPLEMENTATION_STATUS.md)区分下载版、集成线和联调工作树，[分支记录](BRANCH_STATUS.md)保存具体提交归属。

## 1. 按问题选择地图

| 想回答的问题 | 从哪开始 | 一个例子 |
|---|---|---|
| 哪些模块一起改，最低测什么 | [任务导航](architecture/AGENT_TASK_MAP.md) | [监控漏同步](architecture/AGENT_TASK_MAP.md#task-monitor) |
| 某个文件归谁负责 | [文件地图](architecture/FILE_MAP.md) | [Vue 工作区](architecture/FILE_MAP.md#workspace-files) |
| 从页面到服务怎样调用 | [接口与运行流程](architecture/INTERFACES_AND_FLOWS.md) | [HTTP 接口表](architecture/INTERFACES_AND_FLOWS.md#http-api) |
| 字段、计算和持久化有什么约定 | [数据结构与算法](architecture/DATA_AND_ALGORITHMS.md) | [汇总及成本文件](architecture/DATA_AND_ALGORITHMS.md#file-formats) |
| 为何要保留某项保护 | [注释与设计原因](architecture/COMMENT_RATIONALE_MAP.md) | [监控状态的判断依据](architecture/COMMENT_RATIONALE_MAP.md#monitor-guards) |
| 桌面和浏览器如何启动 | [平台架构](architecture/PLATFORM_ARCHITECTURE.md) | [平台责任矩阵](architecture/PLATFORM_ARCHITECTURE.md#platform-roles) |

**例子 · 查一次 Agent 调用**　从[配对和权限](AGENT_ACCESS_DESIGN.md#connect)进入[设置页面](architecture/INTERFACES_AND_FLOWS.md#agent-ui)，再看[工具与网关](architecture/INTERFACES_AND_FLOWS.md#agent-gateway)、[授权和回执](architecture/DATA_AND_ALGORITHMS.md#agent-data)、[失败保护](architecture/COMMENT_RATIONALE_MAP.md#agent-guards)及[专项测试](architecture/AGENT_TASK_MAP.md#task-agent-access)。跨开发会话的[任务交接](AGENT_HANDOFF.md)是独立工具。

**其他模块**　[公司与账簿](architecture/AGENT_TASK_MAP.md#task-companies) · [只读服务器来源](architecture/AGENT_TASK_MAP.md#task-source-cache) · [成本工作台](architecture/INTERFACES_AND_FLOWS.md#cost-wave2) · [本地开票草稿](architecture/INTERFACES_AND_FLOWS.md#invoice-draft-flow) · [电税对照](architecture/INTERFACES_AND_FLOWS.md#etax-flow) · [税务知识库](architecture/AGENT_TASK_MAP.md#task-tax-kb) · [OFD 预览](OFD_PREVIEW.md) · [独立官网](../website/README.md)

税务知识库开发线为[统一税费知识库、12366 两专项与本机缓存](TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md#tax-04-verification)提供独立查询入口，起始页与知识库共用办税月历。三源单独联网检索按需翻页，支持主源主题、指南目录、表证单书、附件元数据及点击阅读引文。优先实测总局、江苏、上海，13 地电税网页开放直达。江苏查询使用江苏数据，网页受限时提供北京参考。其余 22 地暂不列入查询菜单。官方请求按站点与代理短时复用连接，常用词仅保存在当前浏览器。

开发前完整阅读 [AGENTS.md](../AGENTS.md)，按[开工步骤](architecture/AGENT_TASK_MAP.md#task-start)确认工作树，从[快速索引](architecture/AGENT_TASK_MAP.md#quick-lookup)进入命中的规则全文及任务行。回溯旧行为按[脱敏索引](legacy/OLD_WORKSPACE_CHANGELOG_INDEX.md)处理。

## 开发工具接力入口

[通用交接协议](AGENT_HANDOFF.md) 与任务导航的交接行定义独立开发小工具。它以仓库外 JSONL 为任务事实、Markdown/JSON 为可重建交接视图，复用现有文档导航，不接入 InvoiceHub 产品 API、数据库或源发票目录。

功能约束按需读取：[提取与分类](architecture/rules/INVOICE_EXTRACTION.md)、[成本](architecture/rules/COST_ANALYSIS.md)、[监控与关闭](architecture/rules/MONITORING.md)、[页面/单据/预览/皮肤](architecture/rules/WEB_UI.md)、[做账](architecture/rules/BOOKKEEPING.md)、[税务设计](architecture/rules/TAX_WORKBENCH.md)、[Windows](architecture/rules/WINDOWS.md)、[macOS 参考壳](architecture/rules/MACOS.md)、[Tauri 宿主](architecture/rules/TAURI_HOST.md)、[构建与发行](architecture/rules/RELEASE.md)。先按 [任务快速索引](architecture/AGENT_TASK_MAP.md#quick-lookup) 定位全部命中项，再读取规则全文及对应实现章节；AGENTS.md 保留全局必读规则。

`website/` 是公开产品介绍站点，可直接打开 HTML，也由现有 localhost 在 `/website/` 提供随包资源，运行方式见 [官网维护说明](../website/README.md)。设置页「官方网站」同窗口进入该路径，并可返回「设置 → 关于」。发票、成本、单据和工具四视图只消费本地合成演示数据，打印仅为动画，税率换算仅为官网概念示例；它不进入下方业务数据链，也不替换 `web/` 的 localhost 应用。`src/invoice_hub/website.py` 的精确白名单联动 HTTP、共享 Build ID、源码快照与双平台组装；公网部署及更新 Feed 独立，源码和静态检查不构成平台成品或浏览器视觉验收。

## 2. 事实来源和状态标记

架构说明采用以下优先级，不把历史描述机械地当作当前事实：

| 优先级 | 来源 | 用途 |
|---|---|---|
| 1 | `AGENTS.md` 与按任务引用的 `docs/architecture/rules/` | 全局边界与所属功能的强制规则；规则页迁移不降低约束效力 |
| 2 | 当前基线源码与测试 | 当前真正执行的行为、接口和数据结构 |
| 3 | `README.md`、`IMPLEMENTATION_STATUS.md` 等真值文档 | 运行方式、完成状态和验收口径 |
| 4 | `CHANGELOG.md` | 设计如何演进、某个保护逻辑为什么出现 |
| 5 | `docs/BASELINE_FROM_OLD_PROJECT.md` | 旧项目迁移基线，不代表重构版目录和实现 |
| 6 | `docs/legacy/OLD_WORKSPACE_CHANGELOG_INDEX.md` | 旧工作区功能与故障的脱敏查询路线，不是原始 Changelog 或当前行为真值 |

文中使用四种状态：

- **当前实现**　有源码或测试证据。涉及开发线时按[分支状态](BRANCH_STATUS.md)区分本地集成、工作区改动与公开 main。
- **历史原因**：用于解释设计形成过程，不表示旧实现仍然存在。
- **未启用能力**：保留接口或页面，但当前正式产品明确禁用。
- **架构债务**：当前可以运行，但结构、重复或测试覆盖仍有维护风险。

公开历史采用新的根提交，不与旧私有版本、包、Tag 或收据建立可误解的来源关系。版本/依赖单一真值、平台 runtime、SBOM、源码快照和 CI 门禁仍必须闭合；公开二进制只能从新的 RC 输入、完整性、签名和嵌入身份生成。

Tauri 2 只提供窗口、托盘、单实例、原生面板、打印、后端生命周期、随机令牌 Host RPC 和 updater，继续复用 Python/FastAPI/Web/monitor 业务核心。它只能绑定 `127.0.0.1:8766`，未知端口占用必须失败；不能自动换端口或接入旧实例。

<details>
<summary>展开桌面宿主握手、恢复测试与发布边界</summary>

当前代码边界已实现固定端口的 spawned-child ownership：Host 先读取 bundle manifest 的原始字节并要求 SHA-256 与编译期 `INVOICE_HUB_BUNDLE_MANIFEST_SHA256` 相等。裸源码 checkout 没有该输入，因此以状态 `78` 退出；development assembler 则从 allowlisted core、schema-3 manifest 和显式 venv launcher stage 资源后注入该哈希，release profile 仍需独立的正式发行输入。Host 以新 challenge 要求 backend 回传 HMAC-SHA256，随后复核 child PID、build/package identity、静态首页和 OpenAPI 的精确 HTTP 方法。读取严格的 `startup_surface` 偏好后，必须再次发起 fresh challenge/HMAC 与 identity 复核，才 arm 授权并选择 `desktop` 的无 IPC WebView 或 `browser` 的 host-only 固定 origin opener；托盘和单实例重开同一 surface，desktop 关闭只隐藏窗口且不停止 monitor。Tray Quit 与 macOS 自定义应用菜单/Cmd-Q 只请求同一个 `app.exit(0)`；应用菜单不使用会直接绑定原生 `terminate:` 的 predefined Quit。Host 收到普通 `ExitRequested` 后请求结构化 `keep_monitor` shutdown 并有界等待 owned child，错误或超时后显式 `kill + wait`，无法确认 child 已退出则阻止 host 退出；update commit 期间普通 Quit 同样被阻止，只有 macOS 已准备 update relaunch 可跳过重复关闭。外部 AppleScript quit、Force Quit 或信号可以绕过该事件，不属于有序退出承诺。Host 只把 Host RPC token 传给其直接启动的 Python backend，backend 启动时捕获并从 descendant 环境清除；token 不进入 Web、Tauri command/event、API 响应或日志，携带 token 的 private loopback 请求显式绕过环境代理。Rust dialog 最多 120 秒，Python 等待 125 秒并在四条 picker route 上把 private failure 固定映射为脱敏 503；release-host updater metadata 与下载对象另有 5 秒时限。development profile 的 updater 委托明确禁用；它必须显式给出已存在、canonicalize 后与 bundle/core 及完整 macOS `.app` 容器双向不包含的绝对 `INVOICE_HUB_DEV_STATE_ROOT`，`Contents` sibling 同样拒绝，并在启动 Python child 前清除它。enabled updater 只在 startup gate 释放、`BackendHost` manage 后激活；激活先从 expected runtime dir 恢复 marker，随后才接受检查或安装。L9/P1-Q 已使用隔离 state root 验证 `127.0.0.1:8766` owned backend、health/background ready、首页/静态资源、desktop 默认值，以及 clean-commit 样本上真实 Cmd-Q 的 shutdown POST、stopped state、host/backend/PID/端口清理；打开的 SSE 连接由显式 `kill + wait` 兜底收束，且未触碰真实 Application Support。外部终止仍不属于该结论。该样本没有覆盖原生面板、browser/tray、真实单实例、下载/安装、DMG、签名或任何平台 release smoke。

Tauri `setup` 在 `BackendHost::launch` 后也不立即将 child 放入 app state：tray 或选定 surface 的任何初始化失败都会先通过同一 structured keep-monitor shutdown 及必要的 kill+wait 收束 owned child；若仍不能确认 child 已退出，setup 会保持阻塞并重试，child mutex 或 `try_wait` 错误也不能伪装成 graceful exit，绝不返回错误后交给 `Drop`。只有确认清理且全部初始化成功后才会释放 startup gate 并 `app.manage`；updater activation 必须再晚于 manage。setup failure 不经过正常 `ExitRequested`，且 Drop 不构成可靠收尾。

L10-R/C 建立的 monitor recovery foundation 仍是运行时安全不变量：全部 marker 或 bridge 操作必须携带并前后复核 released owned lifecycle lease（generation、phase、health/owned/process PID、state scope）。它只暂停已 `running && ready` 的 owned monitor，已有/损坏/跨 scope marker、ownership loss 或操作失败都保留恢复义务并 fail closed；Unix marker store 的最终读写/删除固定使用 opened-directory descriptor 和 no-follow `openat`/atomic no-clobber `linkat`/`unlinkat`，遵循目录锁协议的整段 load/publish/clear 串行化已闭合，stale-clear 在锁内重读，publish/clear 在最终 link/unlink 后同步目录元数据，绕过协议的同用户直接文件编辑不在保证内；Windows 已有相对已打开目录句柄、拒绝 reparse point 的 source-level marker store，最小 `x86_64-pc-windows-msvc` 临时 crate 交叉编译已通过，但没有 Windows runtime 证据，完整 Tauri Windows target check 仍因 `ring` 的 `assert.h` 依赖阻塞。

L10-D 把这些 seams 接入运行时而不扩大公开 API。`BackendHost` 私有保存已有 ownership secret；每个 Rust recovery 请求和精确 Python 响应都由 fresh challenge 与 HMAC-SHA256 transcript 双向绑定，Python 拒绝 incomplete/tampered/non-empty/replayed 请求，普通 bridge HTTP 行为不变。Host 保留完整 cloneable `Update`，并从 version/target/download URL/signature 计算不公开的域分隔 artifact identity。`update_install` 先消费 fresh candidate 并启动 latch-blocked worker，只有精确 `{"ok":true}` 写入并 flush 后才放行 Tauri `download` 内置验签 -> recovery pause -> `install` -> platform relaunch；writer/spawn/latch loss 进入 `CommitLost` 且没有下载、marker、monitor 或安装副作用。startup restore 或事务失败保留 marker、保持 backend/WebUI 诊断并阻断后续 updater。Windows 在 updater `on_before_exit` 中确认 managed backend 已终止后才启动 installer；macOS 安装返回后先停 backend、标记 relaunch prepared、再 `request_restart()`。本轮没有运行真实 Feed、monitor、updater、installer、restart 或制品构建，源码接线不等于平台验收。

L10-E 将运行验证收窄为不可安装的 development recovery smoke。ordinary development/internal-alpha 保持 updater-disabled；只有显式 recovery staging 才写固定不可达 HTTPS loopback endpoint、无验签能力 key sentinel 和精确三字段 updater 对象。隔离 runner 使用临时 HOME/state/runtime/watch、关闭自动更新检查并预置同 scope marker，且自身 localhost allowlist 只有 health、monitor status 和 monitor stop；它不调用 update check/install 或 bridge start。macOS arm64 样本已恢复 owned monitor 到 `running && ready`、删除 marker、显式停止 monitor并完成进程/端口/临时目录清理，runner 报告 `update_requests=0`。该证据仍不能扩大为 Feed、候选、下载、验签、安装、restart 或发行验收。

public-preview 的成品 smoke 与 L10-E 保持隔离：它不复用 development state root，而是从 mounted DMG 复制 App、独立验签/receipt、为复制件保留 quarantine，并只经 `open -n -W -g` 的 LaunchServices 路径注入临时 `HOME`。直接执行 `Contents/MacOS` 会在 Tauri 的 AppKit 注册阶段失败，不能当作用户启动或 Gatekeeper 样本。发布 smoke 只允许 health、monitor start/status/stop 和固定 `stop_monitor` shutdown；当 shutdown 已被接受时，SSE generator 必须结束，以免 WKWebView 的 EventSource 让 Uvicorn 无法完成 graceful exit。该 runner 已有聚焦契约；本轮同源 DMG 的离线与实际默认配置验收已分别记录，隔离 HOME 自动烟测未通过，所有者确认按所披露的范围发布预览。

固定 endpoint/method/origin 本身仍不是 ownership proof；只有上述 L10-D recovery 调用具有请求/响应双向认证。后续增加 endpoint、body 或状态字段时必须同步更新域分隔 transcript、Python replay/空 body 校验和 Rust 常量时间响应 proof 校验，且不得向候选固定端口发送 bearer secret。

源码采用单仓库共存，平台成品采用互斥边界：Windows 或 macOS 的 checkout 都可包含另一平台工程，但 Windows ZIP 与 macOS `.app/DMG/Sparkle ZIP` 的构建输入、依赖锁、运行时和启动器分别受独立白名单与反向平台拒绝门禁保护。共享 `src/`、`web/` 只避免业务分叉，不表示平台壳或 runtime 可以交叉进入成品。

退休的预公开包和平台资产只保留在私有备份中，绝不能上传、配对或用作公开 Release 证据。macOS 正式发布仍需要新的 Developer ID、签名和公证证据。

</details>

## 3. 第一性原则

### 3.1 真值与投影

- 源 PDF/OFD/XML 发票是业务事实。
- 普通 CSV/XLSX、成本 CSV/XLSX 和状态 JSON 是可重建投影。
- SQLite 只保存任务、事件、设置和缓存能力，不保存发票主数据。
- 删除同步只删除投影记录和状态，不删除源发票。

### 3.2 准确性优先

- 字段策略是“宁可空，不要脏值”。
- 金额必须通过合法格式校验；PDF 优先使用同页 `价税合计/小写` 锚点、货币符号、唯一有序三元组和 `0.02` 算术容差，失败后只允许同行或紧邻货币值的明确标签证据。
- 文件名不能回填正文缺失的核心字段，只能辅助同票家族、重复判断和路径展示。
- `invoice_type` 与 `business_type` 是两个独立维度；证据冲突必须保留冲突而不是强行覆盖。
- 用户手改的 `销售方/开票金额/发票号码` 优先于自动纠偏。

### 3.3 快速启动但后台自愈

- `/` 和 `/api/v1/health` 应尽快可用。
- 首轮普通汇总、成本同步和诊断在后台自动执行。
- monitor 是独立 daemon，不是 FastAPI 内线程。
- monitor 启动成功必须代表首次同步、观察器或周期兜底、补漏同步都已初始化并写入 `ready=true`。

### 3.4 路径隔离

- `watch_dir`：源发票及成本三件套。
- `workspace`：普通汇总和业务监控日志。
- `state_dir`：lock、processed、manual overrides、monitor status。
- `runtime`：localhost PID、SQLite、服务日志、偏好和皮肤。桌面包按用户定位，独立 Windows core 由包内配置定位。[升级与回退](release/RELEASE_READINESS.md)须区分两类入口。
- 每个活动目录通过 SHA1 派生的 `target_id` 获得独立档案。

<a id="overview"></a>

## 4. 总体架构

```mermaid
flowchart TB
    Host["Tauri 2 桌面宿主"] -->|启动与校验| API["FastAPI /api/v1"]
    Host --> Web["Vue 工作区或经典页"]
    Browser["系统浏览器"] --> Web
    Web -->|同源 HTTP| API
    API -->|SSE| Web
    API --> Services["领域服务与 AppState"]
    Client["开发版 MCP / CLI"] -->|本机私有通道| Gateway["AgentGateway"]
    API -->|配对、授权与审批| Gateway
    Gateway -->|按策略读取| Services
    Services -->|启停与同步请求| Monitor["独立监控进程"]
    Monitor --> Parse["提取、分类、同票核对"]
    Source["活动目录源发票"] --> Parse
    Parse --> Projection["普通汇总与成本投影"]
    Services -->|查询| Projection
    Monitor --> DB["SQLite 任务、事件、设置与缓存"]
    Services --> DB
    Gateway -->|审计与授权| DB
```

桌面端由 Tauri 2 启动 Python 后端，工作区 `/workspace/` 与经典页 `/` 共用服务。浏览器也可直接访问运行中的本机服务。监控进程保持独立。Agent 网关随 FastAPI 启停，管理页面使用 HTTP，客户端调用走本机私有通道。独立官网使用合成数据，不参与业务计算。

理想依赖方向是“外层适配器依赖内层领域和服务”。ENG-03 之后，用例实现在 `services/` 下的领域服务里；`AppState` 是组装根，持有共享的 config、活动 TargetProfile 与 RLock，把各领域服务暴露为公开属性，并保留切换 watch_dir、删除所选两条跨域编排；路由以 `state.<服务>.<方法>` 直接调用领域服务（ENG-08）。

<a id="folders"></a>

## 5. 目录树与职责

```text
仓库根
├─ AGENTS.md / CHANGELOG.md / README.md      治理、演进和使用真值
├─ config/                                   本地配置；不得泄露业务绝对路径
├─ .github/workflows/                        非发布 CI；不持有签名与发布权限
├─ docs/                                     架构、迁移、监控、Git、平台与发行手册
├─ frontend/                                 Vue 工作区源码，构建到 web/static/app/
├─ src-tauri/                                当前桌面宿主、原生交互与后端生命周期
├─ macos/InvoiceHubMac/                      SwiftUI/WKWebView 参考壳与迁移资料
├─ requirements/                             按平台/用途拆分的输入与哈希锁
├─ scripts/dev/                              开发测试和构建入口
├─ scripts/tools/                            随包做账 runner 包装
├─ scripts/windows/                          正式 Windows 启停和 monitor 入口
├─ src/invoice_hub/
│  ├─ mcp/                                   MCP 协议、客户端、工具目录与预制任务
│  ├─ invoicing/                             开票规则与模板
│  ├─ domain/                                领域模型与外部契约
│  ├─ bookkeeping/                           W8/W9 做账状态、校验、映射和批次
│  ├─ bank/                                  银行对账单/回单整理、勾稽、建议分录与脱敏底稿（命令行）
│  ├─ extraction/                            票头提取、分类、同票纠偏
│  ├─ projections/                           汇总、成本、单据及 Excel 模板
│  ├─ targets/                               配置解析、运行目录和档案隔离
│  ├─ storage/                               原子文件操作与 SQLite 仓库
│  ├─ monitoring/                            daemon、lock、事件合并和同步
│  ├─ services/                              AppState 组装根、各领域服务、monitor bridge、皮肤与更新服务
│  ├─ api/                                   FastAPI 页面/API/SSE 适配
│  ├─ platform/                              Windows 原生交互边界
│  ├─ release/                               双平台清单、组装、验证、SBOM、Feed、源码快照
│  └─ runners/                               绑定批次 manifest 的随包 runner
├─ web/templates/                            真实 HTML 页面结构
├─ web/static/                               公共 CSS、页面 JS、内置皮肤
├─ tests/                                    Python、API、静态前端和发布契约
├─ 发票文件/                                 脱敏默认 watch_dir 占位
└─ 根目录 BAT                                Windows 启动、两种停止方式与环境诊断
```

详细到每个文件的地图见 [FILE_MAP.md](architecture/FILE_MAP.md)。

## 6. 运行态拓扑

```mermaid
flowchart LR
    Watch["watch_dir<br/>PDF/OFD/XML"]
    Cost["watch_dir<br/>成本发票明细.csv<br/>成本发票汇总.xlsx<br/>成本开票状态.json"]
    Runtime["runtime"]
    Profile["targets/{target_id}"]
    Workspace["workspace<br/>发票汇总.csv/xlsx<br/>文件变化监控日志.txt"]
    State["state<br/>lock / processed / overrides / status"]
    Local["localappdata<br/>monitor 子进程环境"]
    Global["server.pid / server_state.json<br/>invoice_hub.db / 服务日志"]

    Watch --> Cost
    Watch -->|"canonical path → SHA1[:16]"| Profile
    Runtime --> Profile
    Profile --> Workspace
    Profile --> State
    Profile --> Local
    Runtime --> Global
```

`server_state.json` 只诊断 localhost。monitor 真值是存活 PID 加 `state_dir/.invoice_monitor.lock`。成本产物必须留在 `watch_dir`；普通汇总必须留在对应档案的 `workspace`。

## 7. 主要模块如何协作

| 模块 | 主要入口 | 负责 | 不负责 |
|---|---|---|---|
| `domain` | `InvoiceRecord`、`CostAnalysisSnapshot`、`TargetProfile` | 稳定的数据契约 | 文件扫描和业务编排 |
| `targets` | `load_config`、`target_profile_for`、`ensure_runtime_layout` | 配置、路径解析、冲突隔离 | 发票内容 |
| `extraction` | `extract_invoice_record`、`apply_invoice_family_corrections` | 票头证据、分类、同票纠偏 | CSV/XLSX 展示 |
| `projections` | `build_summary`、`CostProjectionService`、单据函数 | 可重建投影和报表 | 长期主数据 |
| `bookkeeping` | `VoucherExecutabilityValidator`、映射/迁移/批次仓储 | W8/W9 做账协议与确定性状态 | 浏览器自动化和平台窗口 |
| `bank` | `workpaper.run`、`boc` 适配器、`RedactedView` | 银行流水标准记录、勾稽、回单匹配、建议分录与私有/脱敏底稿 | `凭证/` 状态写入、账套或税局操作、HTTP 路由 |
| `storage` | `atomic_write_json`、`SQLiteRepository` | 原子读写、任务、事件 | 发票主存储 |
| `monitoring` | `run_monitor`、`MonitorSynchronizer.run_sync` | 持续观察、变化判断、自动重建 | Web 页面生命周期 |
| `services` | `AppState`（组装根）、各领域服务（`bookkeeping`、`documents`、`costs`、`dossier`、`preview_print`、`invoice_selection`、`invoice_list`、`invoice_rename`、`settings`、`diagnostics`、`monitor_control`、`background_sync`、`about`、`appearance`、`ocr`、`server_shutdown`、`company_registry`（WS-07 公司清单，`state.companies`）、`company_views`（按公司只读目录，`state.company_views`））、`MonitorBridge`、`SkinService`、`UpdateService` | 用例编排、并发锁、平台协调与受限更新检查 | HTTP 细节 |
| `mcp` 与 `cli` | `GatewayClient`、`AgentGateway` | 开发版的本机协议、授权和过滤 | 直接改写发票与投影 |
| `api` | `create_app` | HTTP、错误码、静态文件、SSE | 重复业务算法 |
| `platform` | `pick_directory`、`open_local_path` | 平台适配与桌面宿主桥接，Swift 壳仅作参考 | 领域判断 |
| `release` | `build_core`、三类 manifest、`provenance`、`update_metadata`、`sbom`、`source_snapshot` | 脱敏确定性包、身份/依赖证明、从真实产物/收据/Tag 派生的更新元数据与对应源码；公开 Feed 在 macOS 用 Tag 派生验证器复验实际成品 | 用户业务数据迁移或外部平台发布 |

<a id="pipeline"></a>

## 8. 端到端主链

一次普通重建的核心路径是：

```text
BAT/页面/monitor 触发
  → MonitorControlService.bridge_rebuild或 MonitorSynchronizer.run_sync
  → supported_invoice_files
  → extract_invoice_record(PDF/OFD/XML)
  → apply_invoice_family_corrections
  → build_summary → workspace/发票汇总.csv + xlsx
  → CostProjectionService.rebuild
  → build_cost_analysis_outputs
  → watch_dir/成本三件套
  → SQLite event
  → /api/v1/events/stream
  → 页面按事件刷新
```

接口、错误和完整时序见 [INTERFACES_AND_FLOWS.md](architecture/INTERFACES_AND_FLOWS.md)。算法和数据校验见 [DATA_AND_ALGORITHMS.md](architecture/DATA_AND_ALGORITHMS.md)。

源文件预览也是主数据链旁边的只读流程：`services/preview_print.py`逐条复核选择身份和 `watch_dir` 边界，`FilePreviewService` 保存短期不透明作业、文件签名和按需 PNG/纯文本缓存；PDF/OFD/SVG 与打印复用 `document_rendering.py` 的 MuPDF 层，常见图片由 Pillow 解码，未知格式只提供元信息。浏览器不接收绝对路径，主动内容不进入 DOM，流程不写源票、投影、runtime 文件或 SQLite 发票主数据。

批量打印是主数据链旁边的只读流程：`services/preview_print.py`重新校验勾选身份并按同票家族选出当前 `watch_dir` 内的 PDF，`InvoicePrintService` 在工作线程中生成有时限和容量上限的内存 PNG 页。独立打印页等待全部票面完成 `load + decode` 和两次浏览器渲染帧，再调用 `window.print()`；命名页只声明横/纵方向，纸型沿用打印机或用户选择，票面盒使用页框百分比而非固定 A4 或动态打印视口尺寸，避免预览重排反馈。该流程不写源发票、普通/成本投影或 SQLite 发票主数据，也不能把浏览器对话框状态解释为实体打印结果。

## 9. 新开发者阅读顺序

1. 先完整读取 `AGENTS.md`，再按任务快速索引读取命中的功能规则；下列源码学习路线用于相应模块，不要求每个窄任务遍历全部步骤。
2. 阅读本页第 3 至第 8 节，建立系统模型。
3. 阅读 `domain/models.py` 和 `targets/paths.py`，理解契约和路径。
4. 阅读 `extraction/parsers.py`、`projections/summary.py`，跟一次普通汇总。
5. 阅读 `projections/cost_analysis.py`、`projections/costs.py`，理解成本算法与状态。
6. 阅读 `monitoring/daemon.py`、`monitoring/sync.py`、`services/monitor_bridge.py`，理解持续运行。
7. 阅读 `api/app.py`、相关模板和页面 JS，理解用户界面如何消费状态。
8. 阅读 [PLATFORM_ARCHITECTURE.md](architecture/PLATFORM_ARCHITECTURE.md)，区分共通核心与 Windows/macOS 适配边界。
9. 用 [AGENT_TASK_MAP.md](architecture/AGENT_TASK_MAP.md) 选择任务入口和测试范围。

## 10. 当前架构债务与未启用能力

| 状态 | 事实 | 维护含义 |
|---|---|---|
| 当前实现 | 用例按领域在 `services/` 下，路由直接调用 | ENG-03 拆分、ENG-08 删除转发后，AppState 只剩组装、共享状态、health 与两条跨域编排；新用例写进对应领域服务，不加入 AppState（接线测试会检查 AppState 的公开方法集合）。HTTP 层按领域在 `api/routes/` |
| 架构债务 | `cost_analysis.py` 与 `costs.py` 仍有 `_decimal_text` / 遗留兼容键的对应实现（分组空白折叠与 `_invoice_status()` 已在 `codex/v1.2-closure` 共用） | 修改公式仍须双向核对并跑成本全链测试 |
| 架构债务 | 路径规范化在 `targets`、`monitoring`、成本和选择合计中有不同语境实现 | 不能仅凭函数同名就机械合并 |
| 架构债务 | `base_head.html` 存在，但页面仍各自维护 head 和资源版本 | 静态资源变更必须逐模板核对版本参数 |
| 当前实现 | 工作区、成本 V2 和经典首页有合成浏览器回归及 Linux CI 作业 | 覆盖范围和复跑方式见 [ENG-05](PRODUCT_BACKLOG.md#eng-05) |
| 当前实现 | Windows 与 macOS 均有 Tauri 桌面宿主 | 桌面、浏览器回退与 BAT 分开验收，见[平台架构](architecture/PLATFORM_ARCHITECTURE.md) |
| 发布阻断 | Windows 与 macOS 正式脚本已实现但真机/签名证据未齐 | 自动化通过不等于 ZIP/DMG 已放行，必须分别执行平台手册 |
| 当前实现 | 支持按需 PaddleOCR 官方 API 或自建服务 | 正式包不内置本地 OCR 运行时，实网及真实样本另验 |
| 当前实现 | SQLite 建有 `settings` 和 `cache` 表 | 开发版 Agent 用 `settings` 保存配对元数据与规则。发票仍以源文件为准 |

## 11. 文档维护规则

按[收尾清单](architecture/AGENT_TASK_MAP.md#task-closeout)选择需要更新的地图、用户说明和验收记录。新增文档要能从[文档导航](README.md)经对应专题到达。改动架构总图涉及的模块关系时同步本页。

- 回溯旧工作区功能或故障：使用 `docs/legacy/OLD_WORKSPACE_CHANGELOG_INDEX.md` 的脱敏路线；私有原文不得进入公开工作树。
- 不在文档中写本机业务绝对路径、真实发票信息、运行态快照或本地配置值。
- 不维护易漂移的固定测试总数；以当前测试收集结果为准。
- 每次基线切换必须记录分支、commit、验收状态，并更新 `CHANGELOG.md`。

## 12. 相关真值文档

- [文档导航](README.md) · [首次使用](USER_GUIDE.md#start) · [Agent 与 MCP](AGENT_ACCESS_DESIGN.md#connect)

- [`AGENTS.md`](../AGENTS.md)
- [`CHANGELOG.md`](../CHANGELOG.md)
- [`README.md`](../README.md)
- [`IMPLEMENTATION_STATUS.md`](../IMPLEMENTATION_STATUS.md)
- [`MIGRATION_GAP_CHECKLIST.md`](MIGRATION_GAP_CHECKLIST.md)
- [`BASELINE_FROM_OLD_PROJECT.md`](BASELINE_FROM_OLD_PROJECT.md)
- [旧工作区功能与故障回溯索引](legacy/OLD_WORKSPACE_CHANGELOG_INDEX.md)
- [`MONITORING_AND_LOGGING.md`](MONITORING_AND_LOGGING.md)
- [`MAC_WINDOWS_WORKFLOW.md`](MAC_WINDOWS_WORKFLOW.md)
- [历史净化执行记录](release/HISTORY_SANITIZATION_EXECUTION.md)
- [更新体系开发说明](release/UPDATE_SYSTEM.md)
- [平台架构附录](architecture/PLATFORM_ARCHITECTURE.md)

2026-12-15 在 `codex/v1.2-closure`（切自 `codex/be-p4-06-etax-frontend`，均未合流 N2/`main`）完成合成回归收口与独立复核加固：BUG-09/07/08 代码修复与五外观视觉 QA 签收，TAX-01 增公司税务画像与公司级解读笔记（含只读来源拦截、共享锁与回收站禁永久删除），AUTO-02 补充三类官方模板填充器（防公式注入与全文本读回）、`credit_quota` 只读参考与 2 MiB 容量预警/已确认草稿原子预检历史卷，ENG-06 启用 B904/B905/E4/I + 5 个服务模块 mypy 门禁（`check_untyped_defs = true`）。详见 [CHANGELOG](../CHANGELOG.md) 与 [待办总览](PRODUCT_BACKLOG.md#v12-closure-20261215)。
