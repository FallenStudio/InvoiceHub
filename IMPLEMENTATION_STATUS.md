# InvoiceHub 实现状态

[文档导航](docs/README.md) · [开发顺序](docs/PRODUCT_BACKLOG.md#next-delivery) · [分支与提交](docs/BRANCH_STATUS.md) · [验收缺口](docs/MIGRATION_GAP_CHECKLIST.md) · [变更日志](CHANGELOG.md)

**截至 2026-12-22，公开版本为 v1.0.0。** [版本源](src/invoice_hub/version.py)仍为 `1.0.0 / stable`。下表按代码所在位置区分进度。目标版本见[开发顺序](docs/PRODUCT_BACKLOG.md#next-delivery)，提交与工作区见[分支记录](docs/BRANCH_STATUS.md)，历次验证见[变更日志](CHANGELOG.md)。

<a id="agent-status"></a>

## Agent 与 MCP 在哪个版本可用

| 所在版本 | 可用范围 |
|---|---|
| v1.0.0 与本地 `main` | 不含网关和「Agent 与 MCP」设置 |
| 本地集成线 N2（含 N0、N1） | 已实现本机 MCP 与 CLI、配对与吊销、读取授权、脱敏、三客户端配置、事件订阅与审计。工作区有设置、全局审批和活动面板。税务工具包括六项查询和两项需人工批准的提案 |
| 本集成线（含 `codex/agent-preset-tasks` 与 `TAX-06`） | 增加[四项只读预制任务](docs/AGENT_ACCESS_DESIGN.md#presets)、设置页发起与回执、客户端配置检测/更新（`refresh`）、网关重启后工具目录刷新，以及 [TAX-06](docs/TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md#tax-06-prompts-and-qa-design) 5 个只读财税 MCP Prompts、`invoicehub.get_tax_calendar` 办税日历工具、双路检索 `SKILL.md` 与「试试这样用」一键复制引导 |

[如何配对](docs/AGENT_ACCESS_DESIGN.md#connect) · [三款客户端各测到哪一步](docs/AGENT_ACCESS_DESIGN.md#client-acceptance) · [待验场景](docs/MIGRATION_GAP_CHECKLIST.md#agent-gaps)。通用 L1/L2 写工具、真实账套与系统操作均未开放。

## v1.0.0 之后的开发增量

2026-12-18 将 1.2 集成范围限定为当前 N2 功能、三源知识库、日历、皮肤与八个税务工具的衔接。默认脱敏可串联公开检索、全文与提案回执，完整授权可读已登记的地区、准则和行业。提案仍需独立人工批准。缺证据的异常凭证摘要、完整政策引擎、全国深度适配和自动采集不纳入本次验收。发布仍需真实客户端、业务副本与双平台复核。

2026-12-16 [WS-15](docs/PRODUCT_BACKLOG.md#ws-15) 已在当前工作区实现。Ink Pulse 1.5.0 与 Animal Island 2.2.0 使用分层底纹和欢迎卡蒙版，保留原组件按钮、数字与原票面。隔离 Chrome 五种外观桌面及窄屏通过，待用户确认视觉效果。

2026-12-16 用户复核后的当前交互以此为准。知识库默认进入税费知识库，联网与缓存设置可展开，窄屏八栏两行。切至联网须重新提交本地关键词。仅本地可按标签及效力筛选，12366 专项没有地区筛选。月历显示所选月下一截止日，来源异常可刷新。检索、原文分级及窄屏已用合成数据回归，官网完整性仍见 [TAX-04](docs/PRODUCT_BACKLOG.md#tax-04)。

2026-12-16 已将 `codex/be-p4-06-etax-frontend`（本地电税只读工作台前端）与 `codex/v1.2-closure`（BUG-09/07/08、TAX-01 三字段与公司级笔记、AUTO-02 三模板/`credit_quota`/2 MiB 历史分卷、ENG-06 ruff+mypy 及文档复盘）合流至本地 N2（未推送、未合入 `main`）。并从新 N2 切出特性分支 `codex/tax-kb-three-sources-and-ux`（12 月 18 日合流 N2），补齐免登录税务三源（总局法规库 `search5` 在线检索与纯净正文提取、36 省 9 位 `12366` 办税日历机关码修复、`scope=auto|online|local` 查询范围分流）、在起始页顶部挂载月度办税日历并将原欢迎与状态卡下移、侧栏增常驻直达入口，并降低知识库/12366/AI 辅助解读与设置的普通用户使用门槛（常用检索词、右栏首屏免配置全文 AI 辅助卡与设置页三源总览）。以上均为合成数据与本机 Chrome 回归，真实业务、官方空白模板、全量 36 省实站联调与双平台成品仍待验收。

2026-12-16 接续同一税务特性分支推进 [TAX-03](docs/PRODUCT_BACKLOG.md#tax-03)、[TAX-04](docs/PRODUCT_BACKLOG.md#tax-04) 与 [TAX-05](docs/PRODUCT_BACKLOG.md#tax-05)。起始页与知识库共用月历网格，支持 300 ms 悬浮、键盘和触屏。列表默认进入具备五栏目的统一税费知识库，支持六种排序和严格分离的联网查询 / 本地缓存，单列 12366 办税指南和税法查询，三类官方来源均按请求逐页读取。主源标明检索范围，列表顶部支持跳页，综合检索明示只汇总部分结果。原文获取失败时可重试，存在同篇已核对链接时可直达官网。北京、上海同词前两页的编号与顺序匹配。三源原文与列表已分开核对，官网链接指向同篇详情。

2026-12-17 预览反馈已落实。知识库连续换栏可复用 HTTPS 连接，常用词可在当前浏览器增删，地区选择限总局与 14 个地方范围。保留历史地区的日历和笔记。复制全文无需 MCP，精简提问须用同一运行实例。已核对适配器工具目录，真实 WorkBuddy 会话加载和授权仍须另验。

2026-12-17 [TAX-04 续开](docs/PRODUCT_BACKLOG.md#tax-04-follow-up) 优先列出总局、江苏、上海，清空联网检索保留选区。2026-12-16 用独立 Chrome 与临时配置实测，三组均能在应用内检索“增值税”、翻到第 2 页、读原文、浏览表证单书、查看附件信息并从本地重开。江苏与上海另读当地问答。总局和上海在同范围下各与官网首屏匹配 10/10 个标题。江苏官网入口返回 403，应用仍查询江苏公开节点，网页按钮明示北京参考。36 地抽查开放 13 地网页直达，23 地待复查，详见[实站记录](docs/TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md#tax-04-verification)。

主源支持业务与场景目录，12366 支持指南目录、结构化小节、动态原文和表证单书。仅主动阅读时获取引文，附件只保留校验后的元数据。单源自定义排序限官网当页，翻页总数变化会提示。gzip 单次限额解压，缓存 v3 可从旧库增量迁移，AUTO-04 只读不迁移。地区名只作原文展示，税种代码不推测，未核验跨页全量排序与所有地区资料。

2026-12-14—16 已合流本地 N2：[BE-P4-06 前后端](docs/architecture/INTERFACES_AND_FLOWS.md#etax-flow)支持七类本地快照、申报前逐栏分差、异常凭证红灯与回执预演确认，无浏览器采集、自动申报、真实账套写入或 MCP 写工具；Ink Pulse 与 Animal Island 已完成 BUG-09 `:where(body:not([data-page="workspace"]))` 零特异度隔离改造、五外观双尺寸 Chrome 回归与视觉 QA 签收并恢复启用（工作区蒙版/纹理/立绘氛围重设计另记入 `WS-15`）。工作区首屏与跨标签通知联动更新 `#appIconLink`；Tauri 桌面宿主改为主线程串行单次合成，同步更新窗口、任务栏、托盘与 macOS Dock。[图标与皮肤验收缺口](docs/MIGRATION_GAP_CHECKLIST.md)仍保留双平台实测。

| 模块 | 已集成到本地 N2 与本集成线，未进 main | 仍待验收或后续工作 |
|---|---|---|
| 工作区与设置 | 原生业务模块与皮肤适配（含 BUG-09 零特异度隔离并恢复双装饰皮肤）、预览与通知、监控同步修正、15 项设置中心与筛选、关于页离线文档及致谢免责、支持包脱敏、自动化下拉导航，在起始页顶部挂接月度办税日历并下调原欢迎区、侧栏增「税务知识库 · 办税日历」常驻入口、设置 `#tax-kb` 增免登录三源总览；`WS-15` 已实现 | 待视觉确认；待桌面外链、下载与原生交互验收 |
| 成本与模板 | [波次 1 后端](docs/architecture/INTERFACES_AND_FLOWS.md#cost-wave1)、[波次 2 工作台](docs/architecture/INTERFACES_AND_FLOWS.md#cost-wave2)与 BUG-07/08/09 收口均已合流 N2：四台账、三种口径、五类规则模板、多票拆分、三层脱敏推荐、批次核销与 390px 拆票抽屉满宽横滚，单票高级预检与独立 `/costs` 保留 | 待真实业务副本、官方空表上传电税与双平台验收。无自动开具 |
| 开票草稿 | AUTO-02 规则、原双模板与入账清册/批量查验/海关缴款书填充器（防公式注入与全文本读回）、[逐行读回校验](src/invoice_hub/services/invoicing_automation.py)、本地公司[核准档案/计划/读回/暂存/确认/四态列表/同品目分批核销 HTTP 工作流](docs/architecture/INTERFACES_AND_FLOWS.md#invoice-draft-flow)、单票草稿工作台、`credit_quota` 只读参考与 2 MiB 原子预检历史卷；单票桥接独立保留 | 仍仅限本地公司企业购方应税蓝字单票，待真实官方空白模板/编码树、真实业务副本与门户验收。不开放 MCP 写入，无自动开具 |
| 服务器来源 | SFTP 系统凭据、来源绑定和只读消费已接入。可靠游标协议有合成适配器 | 标准 SMB/SFTP 仍核对目录。待实服、凭据库、权限变化及真实性能复验 |
| 本机 Agent | 配对、授权规则、14 个基础只读工具 + 1 个事件等待 + 4 个预制快捷任务（`AgentPresetTasks.vue` 与回执）、9 个税务工具 + 5 个只读财税 MCP Prompts、审计分页、三客户端配置适配器与托管 `refresh` 更新（含双路检索 `SKILL.md` 三代兼容）、网关启动标识重连刷新、N1 `#agent` 管理与全局审批/活动面板及「试试这样用」提问引导 | 待 WorkBuddy、Codex、Claude Code 实机（含 `prompts/list` 原生支持差异）及 Windows SID / 管道验收（见[待验场景](docs/MIGRATION_GAP_CHECKLIST.md#agent-gaps)）。L1/L2 未开放 |
| 税务知识 | 36 省 `znhd` 适配、双栏阅读、有界缓存、全局与公司资料夹级 `.md` 笔记、公司税务画像三字段本地匹配、9 个[税务 MCP](docs/TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md#tax-tools) 工具（含 `get_tax_calendar`）、5 个只读财税 Prompts（`TAX-06`）、全局/页内共用审批卡与「试试这样用」可折叠引导，增设目录路由（共 21 条），优先核对总局、江苏、上海，补齐总局法规库在线检索与正文净化、36 省 9 位 `12366` 日历编码与起始页/知识库双挂载、`scope=local` 查询范围切换与低门槛交互/免配置全文 AI 辅助卡 | 待全量 36 省实站联调与客户端实机验收。公司 B8 仅支持手工记录与显式假设测算，D0–D5、行业图谱原型与电税采集均未上线 |
| 质量与发布 | ENG-06 全量启用 ruff `B904/B905/E4/I`、5 服务模块 mypy（`check_untyped_defs = true`）、复用等价成本计算、补充 macOS 隔离启动诊断、新增 `docs/README.md` 导航与 `check_doc_sync.py` 只读收尾检查 | 待 Linux CI 实跑 `lint-tools` 与 `mypy`；Gatekeeper 终止带隔离属性的样本，尚无隔离 health、monitor 与退出证据。Windows 安装器改造延后 |

N1、BE-P4-05 前后端、BE-P4-06 电税只读前后端、`codex/v1.2-closure` 收口批次及 `codex/tax-kb-three-sources-and-ux` 已合流本地 N2，本分支在此基础上继续合流了抵扣清单维度修复与 Agent 预制任务，均未合入 `main`。正式开具与正式申报均由人工完成，尚无浏览器采集端。
## 多公司工作区当前汇总

下表包含开发线，已发布范围以 [v1.0.0 说明](README.md)为准。[三轮真实验收](docs/MIGRATION_GAP_CHECKLIST.md#ws-real-acceptance)已有 15/37 项勾选，余 22 项。该清单单独记录真实业务与平台覆盖，不能换算为新版开发完成率。

| 任务 | 已实现范围 | 仍待开发 / 明确限制 |
|---|---|---|
| WS-01 | 模块列、公司 / 项目侧栏、首页标签缓存、目录勾选与操作条、原票预览、日期排序和分类配色；浅色 / 深色与 `?no_skin=1` 恢复；Vue 临时识别、添加公司弹窗向导、外壳关机确认与 toast、原生 Vue 模块化（除 `costs` 经典 V1 回退外已全部去 iframe）、当前视图刷新与批量入库交接；2026-11-16 按原型完成视觉对齐并定为[前端设计标准](docs/design/WORKSPACE_UI_STANDARD.md)，后端缺口见 [WS-10](docs/PRODUCT_BACKLOG.md#ws-10) | 待真实资料、原生选择 / OS 拖入、Windows / Tauri、成品与人工视觉复核 |
| WS-02 | 公司清单、六类目录检测 / 补建、独立原生选择、新建向导（支持按需勾选标准子目录子集与附带自定义目录）、导入向导（支持自动发现并一并纳入其它子目录）、根目录重定位与安全硬盘改名、公司级仅移除/原生回收站双模式删除、打开本地目录、映射编辑；目录身份绑定、逐层补建、登记前复核与损坏状态拒绝；同类候选明确选择、计划绑定全部候选身份；自定义与默认文件夹新建预览/确认、公司内及外部跨路径导入、显示名与硬盘原子改名、移除/隐藏与默认恢复、原生回收站双模式确认、基准功能指向分发及根内晋升主槽位；单目录深度查询（`workspace`/`party`/`buyer` 多词检索、日期/金额/税率/票种/业务/重复/项目/标签组合筛选与多字段排序） | 待真实资料、原生弹窗与双平台成品验收 |
| WS-11 | 跨目录 / 跨公司只读全局检索（`GET /api/v1/workspace/search` 与 `⌘K` 全局搜索弹窗，仅读已建投影/项目/标签，不扫盘不切 `watch_dir`）、点击命中自动打开目标目录并定位、侧栏折叠公司项目索引（`GET /api/v1/workspace/project-index`）与命中自动展开过滤、银行流水账户/期间表内快速过滤 | 待真实多公司大容量资料与真机浏览器交互验收 |
| WS-12 | 通用文件与子文件夹有界浏览（`WorkspaceFileBrowser` 标记并禁用符号链接）、拖放/选择文件冲突预览与无覆盖流式上传、安全新建子文件夹、活动监控目录单票 6 字段手改（`InvoiceManualEditModal`）、单文件安全重命名（同步迁移 `manual_overrides.json`）、跨目录计划/确认/意图日志移动归档（`FileMoveModal`）及两步确认原生回收站删除；非监控发票目录继续保持只读边界 | 待真机浏览器拖放、跨磁盘移动、双平台原生回收站与真实资料验收 |
| WS-13 / WS-14 | N0 原生 Vue 4 组 14 项设置，N1 增至 15 项并支持关键词筛选（去除代码块与路径墙，汇集 OCR/服务器来源/税务知识库 `#tax-kb`/工作区 UI 偏好/公司总览跳转）；「关于与更新」升级为 4 张结构化卡片（更新与日志 / 官网与开发者 / 反馈与诊断 / 隐私与致谢）+ 默认折叠技术详情、`release-notes`/`privacy`/`acknowledgements` 应用内离线只读弹窗、问题报告/功能建议分流、`PRIVACY.md` 与 `THIRD_PARTY_NOTICES.md` 更新及打包白名单补齐、`services/diagnostics.py::SupportPackageRedactor` 导出支持包真实脱敏（保留本机真实路径排障） | 待真实默认配置、双平台原生弹窗、系统默认浏览器前台拉起与双平台正式打包成品验收 |
| WS-03 | 公司票面账簿、项目汇总、人工归属、重命名历史与别名移除、公司 › 项目树、经典首页项目列及批量调整项目 | 当前开发范围完成，待真实资料与平台验收 |
| WS-04 | 三类勾稽、明细抽屉、并排记录、跨公司同号检查、监控发票与银行回单缩略图 / 大图、汇总卡片与流水行明细 | 当前开发范围完成，待真实资料与平台验收；非监控发票仍须先切换监控 |
| WS-05 | 草稿生成 / 重生成、审核、移月 / 日期、改记入期、页面导出与预览、期间索引 / 小日历、分录增删、核对表、社保页面、属期文件移动；页面校验 / 导出统一草稿生成时的科目表，社保补齐损坏 / 链接 / 并发保护；明确工资表读取/确认与应发计提 | 待真实工资样本/平台验收；图片识别属 OCR-01；B8 手工记录 / 测算不等于完整税务引擎；命令行导出仍由显式 `--ledger` 指定科目表 |
| WS-06 | 公司目录标签定义、工作区单张 / 监控及非监控目录批量打标与筛选、经典首页标签筛选与右键/菜单打标 | 当前开发范围完成，待真实资料与平台验收 |
| WS-07 | 公司清单、聚合/比较/明细、库存及显式往来/科目期初、历史逐票身份、身份依赖刷新、原型账簿/匹配/抵扣对照（已合流抵扣表 `sheet.reset_dimensions()` 实际单元格读取修复，见[副本复核](docs/MIGRATION_GAP_CHECKLIST.md#deduction-dimensions)） | 未提供序时账连续性不能推断；真实与平台验收 |
| WS-08 | 原始解析缓存、增删改核对、强校验/全重建、完整代际及导出恢复；开发线接入可选可靠变更游标协议与幂等回执日志（BE-P3-03，合成适配器验证） | 真实游标适配器及实服验收（标准 SMB/SFTP 仍完整核对）；真实性能与平台验收 |
| WS-09 | 挂载共享/SFTP 只读来源、文件栏、独立汇总、离线预览、取消与恢复。开发线已接入 SFTP 凭据只写管理 UI（设置页 + 右侧面板）、两步设置预演确认（`settings/preview` + `confirm: true`）、来源模块只读状态与核验时间展示，以及按公司角色和范围读取完整代际的目录、账簿、项目、成本 V2 与勾稽 | 真实游标适配器、真实 SFTP/SMB 服务器及双平台成品/真机凭据验收。做账、税费、全局搜索和远程导出暂未接入 |

## 共享核心和交付边界

- 产品仍是 `v1 localhost`：单一活动 `TargetProfile`、文件为业务真值，SQLite 只保存任务、事件、设置与缓存。
- 共享核心继续使用 Python、FastAPI、Web、CSV/XLSX/JSON 投影和独立 monitor；不为桌面壳重写发票、成本、单据或做账逻辑。
- Windows 与 macOS 源码同仓，但成品必须严格按平台隔离。用户配置、日志、运行态和业务文件均不进入源码或发布输入。
- PDF/OFD/XML 票头与成本明细提取、金额合法性保护、两维分类、同票纠偏、普通汇总与成本投影。
- 独立 monitor、后台 startup sync、文件事件合并、周期兜底、手改三字段保护和可诊断日志。
- FastAPI 页面/API、目录草稿、监控控制、结构化关闭、源文件预览、批量打印、皮肤安全边界和真实表格/TSV 复制。
- 做账 W8/W9 的本地文件真值、状态迁移预览、服务端执行校验、批次 manifest 与只读 dry-run 边界。
- macOS SwiftUI/WKWebView 壳保留为现有平台参考；它不改变共享业务逻辑，也不构成未来 Tauri 发布证据。

- Tauri 2 在固定 `127.0.0.1:8766` 校验后端归属，支持桌面和浏览器。关闭窗口、停止 localhost、停止 monitor 是独立操作。详见[平台架构](docs/architecture/PLATFORM_ARCHITECTURE.md)与[监控规则](docs/architecture/rules/MONITORING.md)。
- 当前发行禁用宿主自动安装更新，未发布公开 Feed。L10-E 仅验证不可安装的恢复样本，internal-alpha 的构建和烟测不证明产品更新、签名或公证通过。详见[更新体系](docs/release/UPDATE_SYSTEM.md)与[发行规则](docs/architecture/rules/RELEASE.md)。
- [通用任务交接](docs/AGENT_HANDOFF.md)是仓库外的开发工具，与产品的[本机 Agent 网关](docs/architecture/rules/AGENT_ACCESS.md)分开。真实资料、凭据、旧私有历史和交接日志不进入公开输入。
- 维护仓库的 Agent 按[开工步骤](docs/architecture/AGENT_TASK_MAP.md#task-start)定位规则和最低验收，按[收尾清单](docs/architecture/AGENT_TASK_MAP.md#task-closeout)主动更新文档。检查工具只读比对任务起点，异常关闭后由接手者补查。
- 自动化记录不替代真实默认配置、Windows BAT、浏览器前台、系统原生弹窗和双平台成品验收。真实账套操作须另行明确授权。
