<div align="center">

<img src="src-tauri/icons/icon.png" alt="InvoiceHub hi. 图标" width="96" />

# InvoiceHub

### 从收票、核对到开票准备与月末复核，一处串起整个月的账前与做账资料。

把散落的 PDF、OFD、XML、银行流水、进项抵扣与工资社保资料夹，整理成看得清、找得到、对得上的本地财务工作台。

[![公开下载](https://img.shields.io/badge/release-v1.0.0-d5ff5f?style=flat-square&labelColor=252820)](https://github.com/FallenStudio/InvoiceHub/releases/tag/v1.0.0)
[![开发候选](https://img.shields.io/badge/candidate-v1.2.0_(preview)-f8f9f5?style=flat-square&labelColor=252820)](#v120-更新特点与主要新增功能)
[![平台](https://img.shields.io/badge/platform-Windows_x64_%7C_macOS_ARM64-f8f9f5?style=flat-square&labelColor=252820)](https://github.com/FallenStudio/InvoiceHub/releases/tag/v1.0.0)
[![Tauri](https://img.shields.io/badge/built_with-Tauri_2-ff8b70?style=flat-square&labelColor=252820)](src-tauri/README.md)
[![许可](https://img.shields.io/badge/license-AGPL--3.0--or--later-d5ff5f?style=flat-square&labelColor=252820)](LICENSE)

**[下载 v1.0.0](#下载与安装) · [v1.2.0 新功能](#v120-更新特点与主要新增功能) · [重点修复](#重点修复与体验打磨) · [产品预览](#产品预览) · [首次使用](docs/USER_GUIDE.md) · [架构文档](docs/DEVELOPMENT_ARCHITECTURE.md) · [更新记录](CHANGELOG.md)**

</div>

---

月底对票、理流水、算成本、备开票、做凭证，不该从一张张打开文件、来回抄数字开始。

InvoiceHub 是一个开源的本地优先多公司发票与财务工作台。登记公司资料夹或选定监控目录后，发票识别与同票去重、原始票面预览、跨公司检索、银行流水与月度资料核对、10 字段待核对与一致性检查、统一成本台账与开票草稿、凭证草稿审核导出、税务公开知识库与办税日历，以及本机只读 Agent（MCP）都可以在同一个工作台内衔接完成；开启独立监控后，新放入的发票会持续在后台增量同步。

**源文件始终留在自己的电脑里，整理出来的结果随时拿得走。**

> **版本边界说明：** 当前 GitHub Releases 公开下载版本仍为 [`v1.0.0`](https://github.com/FallenStudio/InvoiceHub/releases/tag/v1.0.0)。下方 `v1.2.0` 功能说明与新界面截图来自当前 `v1.2.0` 候选分支的隔离合成预览，正在等待隐私与二进制路径收口及双平台成品重打验收，尚未发布 `v1.2.0` 正式安装包。

<p align="center">
  <img src="docs/screenshots/invoicehub-workspace-home.png" alt="InvoiceHub v1.2.0 极简细线公司总览与五柱工作区导航（脱敏示例预览）" width="100%" />
  <br />
  <sub><code>v1.2.0</code> 候选界面预览：极简细线台账「公司总览」、五大业务导航柱、近 6 月票面节奏条与银行/税务/目录总览（全脱敏合成示例数据，不含真实主体与票据）。</sub>
</p>

## `v1.2.0` 更新特点与主要新增功能

相较当前公开版 [`v1.0.0`](https://github.com/FallenStudio/InvoiceHub/releases/tag/v1.0.0)（已包含多公司资料夹、原票预览、跨公司检索、成本 V2、基础凭证导出与按需 OCR），`v1.2.0` 候选版围绕「全月连贯作业流、低打扰台账视觉与可追溯核对」完成全面升级：

- **全新五大业务导航与极简细线台账**：主导航收敛为「总览 / 临时识别 / 资料 / 经营 / 做账 / 核对」，侧栏顶置「全局搜索发票 `⌘K` / 服务器链接 / 税务知识库 · 办税日历」快捷入口；每家公司维持独立标签组且**各标签页与子模块独立记忆滚动位置**；公司总览升级为去套娃细线台账，直出三项核心票面指标、近 6 月票面节奏条、税务台账与银行摘要。
- **全新首页工作台（日程待办 · 截止提醒 · 办税日历）**：单击左上角 `hi.` 一键清空标签（支持 7 秒撤销）进入首页起始台，支持 `日 / 周 / 月 / 年` Notion 风格 Markdown 待办、定下日程时间、勾选原地划去并记录精确完成时刻、跨周期「截止提醒」与一键顺延，并与 12366 月度办税日历双向联动；提供**4 款单实例不丢草稿布局**（待办在左 / 日历在左 / 上下排列 / 嵌入式 7 天周历）与可拖拽调节的 12px 分割条。
- **全系统三层可视化交互导览**：点击侧栏顶栏三折图谱图标或按 `?` 即可打开覆盖全部 9 大模块的交互业务流图谱（每模块配定制 SVG 热点与实时 6 类目录路由/票面公式），支持「总览 → 资料 → 经营 → 做账」核心四步实景聚光灯引导（严守零业务写入、遇未保存草稿或弹窗自动降级为示意图、`Esc` 立即退出）。
- **独立银行流水四页签工作台**：新增独立只读银行流水视图，完整覆盖逐笔明细、余额链校验、回单服务端分页与筛选、月度汇总及自定义列映射；支持受控对账单 PDF 预览，并在源数据变化触发过期冲突时自动锁定旧视图，避免错看错改。
- **独立全宽「月度资料核对」与收付款分摊**：月度核对脱离总览限制独立成页，一屏呈现多月跨目录资料完整度矩阵，支持单月收付款分摊、无发生人工确认、跨模块带返回条溯源，以及联查当月凭证草稿。
- **10 字段发票核对闭环与「一致性」中心**：全部本地发票目录支持点击单枚状态胶囊弹出左右分栏原票对照窗口，修订 10 项核心字段、自动推算金额与法定税率、或一键恢复原始识别；「异常与一致性」集中汇总待核对发票、银行余额断链、错放属期文件与同票多格式差异；发票号码支持一键查看「去向」追溯账簿归属。
- **统一成本台账与本地开票草稿**：在原有成本 V2 基础上新增统一成本台账、库存与开票对照、合同价偏差提示、实开与估价金额拆分及期初依据透明化；新增「开票草稿」模块，覆盖购方档案、开票计划、官方模板填充、逐行读回校验与已开票核销（仅准备与核对草稿，永不自动开具）。
- **凭证审核强化与月末结账前核查**：支持连续审核、跨表历史差异对照、单张恢复、配套备份核查、同公司历史人工科目建议/分歧提示、工资社保模板独立预览与无覆盖初始化、以及「结账前核查」和离线序时账导入核对。
- **免登录税务知识库与电税只读核对**：内置双栏公开税务知识库（总局法规、12366 问答与月度办税日历，带结构化导读与本机 Markdown 笔记，可随时切回「本地缓存」关闭联网）；新增本地「电税只读核对」，整理已获取的电税资料并逐栏比对差异（永不自动申报）。
- **本机只读 Agent 与 MCP 网关**：在「设置 › Agent 与 MCP」提供仅限本机当前用户的 L0 只读通道、默认脱敏视图、按工具/目录的授权规则与活动审计，并支持 WorkBuddy、ChatGPT / Codex 与 Claude Code 一键配置（不开放通用写入、真实账套或系统操作）。
- **服务器只读来源增强**：SFTP 凭据托管至系统钥匙串 / 凭据管理器，支持两步预演确认与公司角色绑定，按完整代际只读消费目录、账簿、项目、成本与勾稽。

## 重点修复与体验打磨

- **多标签与列表交互**：彻底修复多标签页共用滚动容器导致的同步滚动串扰；收敛发票目录工具栏为单主按钮与更新下拉，状态列改为单枚交互胶囊；资料目录行操作收口为单行 + `⋯` 菜单，消除窄屏折行。
- **核对与计算准确性**：修复部分进项抵扣表因异常工作表维度导致的漏读问题；统一成本参考金额十进制口径与同票家族判定；修复银行回单超百条分页、切账户残留旧范围与快照过期锁定。
- **凭证与数据韧性**：强化凭证生成/改期写入中断后的版本核对与只读备份恢复；增加工资/社保变动后的受影响月份重生成引导；修复 12366 征期多行标题转待办校验边界。
- **监控、跨平台与预览**：优化监控子进程回收与有序退出；补充 Windows 临时识别文件共享冲突重试与原票文字层选字缩放；支持在「设置 › 界面与偏好」自定义系统正文字体与字号，完整适配 5 套皮肤（保持原色不变）与 `390px` 窄屏；升级「关于与更新」离线说明与诊断支持包脱敏遮盖。

## 产品预览

> 以下 13 张截屏均于 `2026-12-30` 基于 `v1.2.0` 候选版隔离合成环境实拍（`1440×900 @ 2x`、`2880×1800`，零 PNG 元数据），所有公司名称、往来方、税号、票号、金额、人员与票面内容均为虚构脱敏数据；拍摄说明见 [截图来源](docs/screenshots/README.md)。

### 首页工作台：Markdown 日程待办与 12366 办税日历（新增）

空标签起始页整合 `日 / 周 / 月 / 年` Markdown 待办、日程时刻与精确划去完成时间、跨周期「截止提醒」以及 12366 月度办税日历联动，顶栏可切换 4 款单实例布局并拖拽中间分割条。

<img src="docs/screenshots/invoicehub-home-workbench.png" alt="InvoiceHub 首页双栏工作台：Markdown 日程待办、截止提醒与 12366 办税日历" width="100%" />

### 全系统可视化交互导览（新增）

从顶栏三折图谱图标或 `?` 键打开，一图看懂 9 大模块业务流向与「输入 / 操作 / 去哪看」，支持点击热点切换图解与一键开启核心 4 模块实景引导。

<img src="docs/screenshots/invoicehub-visual-guide.png" alt="InvoiceHub 全系统可视化交互导览弹窗（VisualAtlas）" width="100%" />

### 原始发票高清预览与单胶囊核对（已更新）

新版目录收束工具栏并以单枚状态胶囊承载核对入口；侧滑直看 PDF / OFD（内置 Java 21 原生页面树渲染）/ XML 原票，支持缩放、翻页与 PDF 批量打印。

<img src="docs/screenshots/invoicehub-original-preview.png" alt="新版发票目录与原始电子增值税专用发票侧滑高清预览（脱敏示例票面）" width="100%" />

### 跨公司全局检索（`⌘K / Ctrl+K`，已更新）

只读穿透全部已登记公司的监控与只读目录，按往来方、票号、项目或金额多词组合命中，点击结果一键打开目标公司目录并定位原行。

<img src="docs/screenshots/invoicehub-global-search.png" alt="跨公司全局检索弹窗命中双公司脱敏示例记录" width="100%" />

### 通用文件管理与无覆盖导入（已更新）

发票目录与普通资料目录均可在工作区内浏览子文件夹，支持拖放无覆盖导入、安全改名、跨目录移动归档与系统回收站安全删除。

<img src="docs/screenshots/invoicehub-file-browser.png" alt="新版通用文件管理与无覆盖导入视图" width="100%" />

### 银行流水四页签工作台（新增）

独立只读银行工作台集中呈现期间余额汇总、余额链自动校验、逐笔流水与对方户名摘要、回单分页匹配及自定义列映射，支持受控对账单 PDF 预览。

<img src="docs/screenshots/invoicehub-bank-workspace.png" alt="银行流水四页签工作台与余额链校验视图" width="100%" />

### 独立全宽「月度资料核对」（新增）

按公司一屏呈现多月跨目录完整度矩阵，逐月核验进销项、银行流水、进项抵扣与工资社保齐备度，支持直达单月明细、收付款分摊与结账前核查。

<img src="docs/screenshots/invoicehub-month-review.png" alt="独立全宽月度资料核对矩阵视图" width="100%" />

### 多维账目核对（进销存 / 往来 / 抵扣，已更新）

将成本发票、开具发票、进项抵扣与银行流水集中勾稽，清晰展示期初、购入、销售成本、期末库存与 4 项校验状态及分品目明细。

<img src="docs/screenshots/invoicehub-reconciliation.png" alt="成本发票与开具发票进销存账目核对视图" width="100%" />

### 成本分析 V2 与统一成本台账（已更新）

覆盖开票参考、品目与迁移、定价规则、毛利分析、价格监控、库存对照与服务成本，公开期初依据与实开/估价拆分，缺进项如实标注不猜数。

<img src="docs/screenshots/invoicehub-cost-v2.png" alt="成本分析 V2 统一台账与核对视图" width="100%" />

### 凭证草稿审核、结账前核查与导出（已更新）

结合科目表与多源资料实时校验借贷平衡，支持逐张审核、来源溯源、历史差异恢复与结账前核查，审核通过后导出「通用凭证表（标准）」或指定账套模板。

<img src="docs/screenshots/invoicehub-vouchers.png" alt="凭证草稿审核、借贷平衡校验与导出视图" width="100%" />

### 税务知识库与办税日历（新增）

免登录检索官方公开政策法规与 12366 问答，展示政策有效期、来源分级、收藏与原文阅读入口，并可随时切换「本地缓存」保持零外网查询。

<img src="docs/screenshots/invoicehub-tax-kb.png" alt="税务公开知识库本地缓存检索与政策条目列表视图" width="100%" />

### 本机只读 Agent 与 MCP 设置中心（新增）

以三步就绪状态条与 L0 只读安全边界管理本机配对的外部 AI 客户端，默认脱敏视图且逐次记录活动审计，支持 WorkBuddy、ChatGPT / Codex 与 Claude Code 一键配置。

<img src="docs/screenshots/invoicehub-agent-mcp.png" alt="设置中心本机只读 Agent 与 MCP 配对及客户端配置视图" width="100%" />

## 从收票，到核对与出表

| 这一步 | InvoiceHub 能帮你做什么 |
|---|---|
| **把多公司资料理顺** | Vue 3 五柱工作区支持引导建档或接入已有公司资料夹，自动识别六类资料角色与自定义映射，支持只读挂载服务器目录（SMB / SFTP 凭据托管）。 |
| **把票收齐、找准** | 解析 PDF、OFD、XML 并按 20 位发票号码家族去重；支持行内侧滑原票预览、10 字段对照核对、PDF 批量打印与 `⌘K` 跨公司全局检索；扫描件可按需接入 PaddleOCR。 |
| **把流水与月度对清** | 独立银行四页签工作台核查余额链、回单与对账单；全宽「月度资料核对」与「一致性」中心联动排查缺件、错放属期与收付款分摊。 |
| **把成本与开票算清** | 成本分析 V2 与统一台账透明化期初依据、实开/估价拆分与毛利；「开票草稿」支持模板填充、逐行读回校验与核销（不自动开具）。 |
| **把凭证与日程收口** | 凭证草稿审核、结账前核查、通用标准导出与离线导入核对；首页多布局 Markdown 待办、截止提醒与 12366 办税日历衔接每月节奏。 |
| **把重复活交给后台** | 独立监控 daemon 增量同步并保护手改字段；免登录税务知识库与本机 L0 只读 Agent（MCP）在透明权限边界内辅助日常查询。 |

## 下载与安装

当前公开正式产物、SHA-256 校验和、构建收据与 CycloneDX SBOM 统一发布于 **[GitHub Releases `v1.0.0`](https://github.com/FallenStudio/InvoiceHub/releases/tag/v1.0.0)**（`v1.2.0` 候选版暂未发布正式安装包）：

| 平台 | `v1.0.0` 公开下载 | 校验文件 | 开始使用 |
|---|---|---|---|
| Windows 10/11 x64 | **[InvoiceHub-v1.0.0-windows-x64-portable.zip](https://github.com/FallenStudio/InvoiceHub/releases/download/v1.0.0/InvoiceHub-v1.0.0-windows-x64-portable.zip)**（约 110 MB） | [`.sha256`](https://github.com/FallenStudio/InvoiceHub/releases/download/v1.0.0/InvoiceHub-v1.0.0-windows-x64-portable.zip.sha256) | 解压到新目录，运行其中的 `InvoiceHub.exe`（内置锁定 Python 3.14 与 Java 21 / OFD 组件）。 |
| macOS 13+ · Apple Silicon | **[InvoiceHub-v1.0.0-macos-arm64-preview.dmg](https://github.com/FallenStudio/InvoiceHub/releases/download/v1.0.0/InvoiceHub-v1.0.0-macos-arm64-preview.dmg)**（约 164 MB） | [`.sha256`](https://github.com/FallenStudio/InvoiceHub/releases/download/v1.0.0/InvoiceHub-v1.0.0-macos-arm64-preview.dmg.sha256) | 打开 DMG，将 `InvoiceHub.app` 拖到 `Applications` 后启动。 |

1. **添加公司或选目录。** 首次打开工作区按引导登记已有公司资料夹（或新建标准六类文件夹），也可直接为经典首页选定监控目录。
2. **自动同步与汇总。** 设为监控目录后后台自动增量解析与汇总；需要立即刷新时点击「增量更新」或「重新汇总」。
3. **预览、核对与导出。** 在工作区完成原票预览、跨公司检索、成本分析 V2、多维勾稽、出入库单与通用凭证草稿导出。
4. **按需扩展。** 如需扫描发票或社保截图识别，可在「设置 › OCR 识别」配置 PaddleOCR 官方 API（需显式同意与按公司授权）或自建服务；如需只读查看共享目录，可连接 SMB / SFTP 服务器来源。

桌面窗口和系统浏览器都能使用，在设置中选择启动方式，完整退出后下次生效。关掉桌面窗口只是隐藏；关闭系统时，可以选择是否保留监控。[完整操作说明 →](docs/USER_GUIDE.md)

> 已包含启动响应完整性检查、固定端口冲突引导恢复、分阶段诊断和 Windows 浏览器兜底。遇到启动问题时，可查看[启动排障说明](docs/STARTUP_TROUBLESHOOTING.md)。

> **签名与更新说明：** `v1.0.0` Windows 便携包未代码签名；macOS 包使用 ad-hoc 签名、未经 Apple 公证，首次打开可能需要系统安全确认。当前版本禁用宿主自动更新、未发布公开更新 Feed；如需回退历史预览包，[v0.3.0-alpha.2-opt.1](https://github.com/FallenStudio/InvoiceHub/releases/tag/v0.3.0-alpha.2-opt.1) 保留在 Releases。完整校验和、构建收据、SBOM 及具体已测/未测范围均以 [Releases](https://github.com/FallenStudio/InvoiceHub/releases/tag/v1.0.0) 为准。

## 表格可以重建，原票始终保留

- **本地优先，联网透明。** 核心发票识别、汇总、流水核对、成本与凭证生成均在本机完成。开发/候选版中，办税日历默认允许联网获取 12366 公开征期（可在「设置 › 税务知识库」切换「本地缓存」关闭），按需 OCR、显式更新检查与已配对的外部 Agent 客户端转发规则详见 [隐私政策与数据边界](PRIVACY.md)。
- **不猜金额。** 缺少可靠证据就留空，发现冲突就提示核对；手工修订字段受到保护且可一键恢复原始识别。
- **结果可带走。** 普通汇总、成本资料与通用凭证导出使用标准 CSV、XLSX、JSON；SQLite 只保存任务、事件、设置和缓存，不作为发票主存储。
- **删除与缓存有边界。** 自动同步只调整投影与状态，不删除源发票；勾选删除走系统回收站；历史代际、解析缓存与服务器只读副本均有界自动回收。

## 一起把它做得更顺手

遇到某种票面识别不对，或一条操作总要多点几次，可在软件内「设置 › 关于与更新 › 建议与反馈」一键复制脱敏版本环境后[前往 GitHub 提交 Issue](https://github.com/FallenStudio/InvoiceHub/issues/new)。描述复现步骤即可；请不要公开真实发票、公司资料或凭据。

项目采用 **[AGPL-3.0-or-later](LICENSE)** 许可证。[贡献指南](CONTRIBUTING.md) · [行为准则](CODE_OF_CONDUCT.md) · [安全问题](SECURITY.md)

<details>
<summary><b>开发者文档与源码运行</b></summary>

**首页维护约定：** 仅在大型产品内容更新后，定点修改与更新直接相关的部分。日常修复、性能优化和构建验收记录写入 [CHANGELOG](CHANGELOG.md) 与 [Releases](https://github.com/FallenStudio/InvoiceHub/releases)，不反复改写首页整体布局、文案和截图。

发行包已内置对应平台的 Java 21 / OFD 原票预览组件，按真实页面树输出 PNG，并在组件未变化时复用校验结果。源码开发首次构建运行 `python scripts/dev/build_ofd_preview.py --fetch`；构建、体积及验收范围见 [OFD 预览说明](docs/OFD_PREVIEW.md)。

- [开发架构总入口](docs/DEVELOPMENT_ARCHITECTURE.md) · [Agent 任务导航](docs/architecture/AGENT_TASK_MAP.md)
- [文件地图](docs/architecture/FILE_MAP.md) · [接口与流程](docs/architecture/INTERFACES_AND_FLOWS.md) · [数据与算法](docs/architecture/DATA_AND_ALGORITHMS.md)
- [实现状态](IMPLEMENTATION_STATUS.md) · [迁移清单](docs/MIGRATION_GAP_CHECKLIST.md) · [平台工作流](docs/MAC_WINDOWS_WORKFLOW.md)
- [监控与日志](docs/MONITORING_AND_LOGGING.md) · [项目约束](AGENTS.md)

Windows 源码开发：

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .[dev]
.\启动一站式发票汇总系统.bat -Development
```

默认服务地址为 `http://127.0.0.1:8766/`。Tauri 工具链诊断：

```powershell
.\scripts\dev\tauri-doctor.ps1 --require-ready
.\scripts\dev\tauri-bootstrap.ps1
```

桌面壳开发说明见 [src-tauri](src-tauri/README.md)。

更新协议的工程状态：L10-D 已把这些边界接入 Host RPC/updater/startup restore，响应 flush 后才进入私有 commit，失败保持 `CommitLost` 诊断。L10-E 是不安装更新的隔离恢复样本，记录 `update_requests=0`；`internal-alpha` 也不代表正式更新验收。当前版本禁用宿主自动安装更新，未发布公开更新 Feed。

</details>

## 接下来（`v1.2.x+` 路线）

当前核心工作区重塑、银行流水与月度核对、统一成本台账、开票草稿、税务知识库与本机只读 Agent 已在候选线落地，下一阶段重点推进：

- **发布与隐私收口。** 推进构建路径脱敏（消除二进制与字节码中的本机绝对路径）、历史仓库引用统一迁移至 `FallenStudio/InvoiceHub` 及双平台成品真机验收。
- **税务政策引擎（D0—D5）。** 当前工作区已支持公司税费记录与显式假设的手工测算；完整法规与多税种申报台账将在后续版本复核接入。
- **深度追溯与离线体验。** 规划历史引用与断链全量核查、未入表原文件全链路追溯、独立文件录入练习沙箱，以及首页待办的重复周期与系统级离线提醒（详见[未来工作总览](docs/PRODUCT_BACKLOG.md)）。
- **更多账套模板。** 按真实脱敏样本补充更多记账软件官方导入模板，继续保持人工确认边界。
