# 分支与集成状态

<a id="v120-baseline"></a>

## v1.2.0 主线与构建提交

2026-12-31 [PR #39](https://github.com/FallenStudio/InvoiceHub/pull/39) 将 `codex/v1.2-ux-redesign@a9387a0` 合入 `main`，包含银行跨期余额修复及 #38 的 13 张截图。#38 已关闭并保留分支。

| 用途 | 提交 | 核对结果 |
|---|---|---|
| 开发实现与稳定发布基线 | [`main@733d89a`](https://github.com/FallenStudio/InvoiceHub/commit/733d89a59ec0fdefec4ccec07eb0c0dd4a279880) | 合并的第一父提交为 `b44f1f2`，第二父提交为构建提交 |
| v1.2.0 双端与对应源码 | [`a9387a0`](https://github.com/FallenStudio/InvoiceHub/commit/a9387a02f182e79dc374ea1e333b489ba7b844db) | 与合并提交具有相同的 Git 树 `a61d2ed`。见[验收记录](release/RELEASE_READINESS.md) |

[PR #40](https://github.com/FallenStudio/InvoiceHub/pull/40) 在 `main@aebba08` 同步基线文档。[v1.2.0 正式发布](https://github.com/FallenStudio/InvoiceHub/releases/tag/v1.2.0)于 2026-12-31，标签仍指向 `a9387a0`。官网的[手工下载元数据](release/UPDATE_SYSTEM.md)独立于应用构建发布。

## 合并前的分支记录

下面按日期保留各次合流前的状态。当前下载以 [GitHub Releases](https://github.com/FallenStudio/InvoiceHub/releases/latest) 为准。

2026-12-30 按所有者明确授权，协同 Codex 在 `codex/v1.2-ux-redesign` 完成 `REL-PRIVACY-01` 代码收口（Rust `CARGO_ENCODED_RUSTFLAGS` 路径重映射、内嵌 Python `-B` 防 `.pyc` 缓存与二进制/字节码宿主路径扫描阻断门禁）、全仓 42 个活跃文件（含 `NOTICE`）迁至 `FallenStudio/InvoiceHub` 与 `fallenstudio.github.io`、重写 `README.md` 与 13 张零元数据脱敏截图（确认保留 `WS-18`），清理本地 `src-tauri/.public-preview-staging/`，并将 `codex/n3-unified-integration@a5cb95f` 之后的纯本地重构历史净化压缩为干净 DCO 提交后推送至 `origin/codex/v1.2-ux-redesign`（同步按所有者授权更新线上 `main` 的首页 `README.md` 与 13 张截图，未将未重打验收的 `v1.2.0` 业务代码合入 `main`，既有 `Preview.java` 未暂存删除继续保留未动）。

2026-12-30 从 `codex/v1.2-ux-redesign@f8839b1` 接续，与 Codex `gpt-6.3-astra (high)` 零冲突并行完成全系统三层可视化导览（覆盖全站 9 大模块与「总览 → 资料 → 经营 → 做账」核心链路）、多标签独立滚动修复、目录单行操作收口，以及 `BK-02`、`COST-10`、`WS-20~23`、`AGENT-05` 协同增强（本地 DCO 提交含前后端、测试、构建产物与架构/真值文档）。保持五外观原色、`API_CONTRACT_VERSION` 与 `main@b44f1f2`（`v1.0.0`）不变，未推送、未合入 `main`、未打包、未触碰真实资料夹与既有未暂存删除项 `tools/ofd-preview/src/main/java/com/invoicehub/ofd/Preview.java`，候选继续冻结。

2026-12-30 从 `codex/v1.2-ux-redesign@b3f6539` 接续[首次录入与票面核对](USER_GUIDE.md#folder-guide)。本地 DCO 范围为页面、合成回归、构建资源和文档。未合入 `main@b44f1f2`、未推送、未打包。保留既有 OFD 源文件未暂存删除，候选继续冻结。

2026-12-30 从 `codex/v1.2-ux-redesign@f39f9bb` 接续公司资料夹匹配与录入预览。仅本地 DCO 提交通用代码、合成测试、构建资源与文档，保留既有 OFD 源文件的未暂存删除。未推送、未合入 `main@b44f1f2`，未重打成品。候选仍处于冻结状态。

2026-12-30 从 `codex/v1.2-ux-redesign@7d7d1ee` 接续[三方体验走查](PRODUCT_BACKLOG.md#ux-review-120)。本轮本地提交涵盖首页、公司与目录、银行一致性、税务提示、测试、重建资源和文档。未合入 `main@b44f1f2`，未推送、打包或部署。保留既有 OFD 源文件的未暂存删除。下文历史净化、暂存目录清理与新成品验收仍待处理。

2026-12-30 在 `codex/v1.2-ux-redesign` 接续 `e11f0d0` 分步完成视觉精修、脱敏收口与首页多布局日程/截止工作台开发（均未推送、未合入 `main`）：`575b249` / `4dc1fd5` / `7a39cce`（导航栏与三项顶置快捷入口微调）、`5b68bfa`（五皮肤原色不变的极简台账升级、系统正文字体设置、新电源开关与显式动效）、`98a4146` / `148b272`（全面脱敏收口、铃铛防挤压、合入 Codex `bank-mobile.patch`、回单超 100/200 条服务端分页与 `409` 全入口防死锁）、`a811c72`（桌面左栏 `v-tooltip` 右侧弹出防遮挡与悬停缩放收敛）、`5295b8d`（`hi.` 单击清空标签页与撤销、独立 SQLite 周期 Markdown 待办与重构办税日历）、`781df4e`（可拖拽 12px 分割条与 4 款单实例首页布局含嵌入式 7 天周历）、`82167a9`（协同 Codex `gpt-6.3-astra max` 落地轻量日程时间确认、精确划去完成时刻、跨周期截止前持续提醒、一键延至明天、原记录撤销 `restore_token` 与 12366 多行征期自动清洗），随后补充本轮文档同步提交。`main` 仍停留在 `b44f1f2`（`v1.0.0`），旧候选包继续作废；推送远端或重打成品前须经用户授权净化本地未推送历史提交（`d10b40c` / `e79cb93` / `5b68bfa`）中的旧敏感测试字样并清理被忽略的 `src-tauri/.public-preview-staging/`；工作树开工前既有的未提交删除项 `tools/ofd-preview/src/main/java/com/invoicehub/ofd/Preview.java` 全程保留未动。

2026-12-29 在 `codex/v1.2-ux-redesign`（起点 `codex/n3-unified-integration@a5cb95f`）冻结 `v1.2.0` 发布并分步本地 DCO 提交完成 M0a–M3 产品体验重构与实机 Chrome E2E 收口：`1718e52`（M0a 目录止血与状态单胶囊）、`bf97feb`（M0b 定点迁回 [WS-18](SPONSOR_DONATION_DESIGN.md)）、`926fad4`（设计标准与页面规则）、`2e50efc`（M1-A 五模块导航/唯一公司上下文/独立标签组/单宿主）、`56ece9b`（M1-B 工具栏单主按钮与更新下拉/文案清理）、`d10b40c`（M2 银行逐笔只读接口/对账单 PDF 预览/四页签工作台）、`e79cb93`（M3 总览瘦身/独立全宽月度核对/凭证往返保活）、`e11f0d0`（侧栏 `Escape` 关闭浮层与 Chrome E2E 对齐）。旧候选目录 `dist/candidates/20261229-v1.2.0-*` 已取消发布资格；`main` 仍为 `b44f1f2`（`v1.0.0`），未推送、未合入 `main`、未打标签或部署 Pages。

2026-12-29 M0b 在 `codex/v1.2-ux-redesign@1718e52` 的工作区从 `codex/ws18-sponsor-hold@f8e3ef6` 定点迁回 [WS-18](SPONSOR_DONATION_DESIGN.md)。保留 M0a，未推送或部署。

2026-12-29 在 `codex/n3-unified-integration@00c4c66` 通过全部 6 类 7 项远端 CI（`#52348669599`）并收口 `AUTO-06A/B` 待办记录（`38ce7dd`）后，经用户确认执行独立 `v1.2.0` 升版（同步 `version.py` 及 20 个派生清单与真值文档）。`main` 与公开下载仍保持 `v1.0.0`（`b44f1f2`），未合并 `main`、未打标签、未部署 Pages；`WS-18` 开源打赏方案（含个人收款码）升版时仅保存在纯本地分支 `codex/ws18-sponsor-hold@f8e3ef6`。

2026-12-28 按用户要求将 `WS-18` 开源打赏方案（含个人收款码）单独拆出保存在纯本地分支 `codex/ws18-sponsor-hold`（不推送），从 `963776c` 干净重建 `codex/n3-unified-integration`：完整保留无签名双平台手工下载更新（`manual.json`/`latest.json`）与 GitHub Pages 门禁、正式非快进合入 `codex/release-readiness@b7366e4`、重建干净 `web/static/app/`，并补齐推前护栏、REL-02 许可、隔离 `HOME` 原生 OFD 修复及全套跨平台 CI 修复。`main` 仍为 `b44f1f2`，未合入 `main` 或部署 Pages。

2026-12-24 从 `codex/release-readiness@5249000` 继续。临时克隆预演 `9dbbc4a` 和后续界面增量 `963776c`，仅为[验收记录](release/RELEASE_READINESS.md)。未把两笔提交并入本分支。冻结前不得把预演资源当作候选成品。

2026-12-24 发版准备分支 `codex/release-readiness` 从核验后的 `main@b44f1f2` 创建，在独立工作树快进到 `codex/n3-unified-integration@bc9e892`。只接纳已提交的快照，不接管在建修改。后续合流须复核双方新增内容和前端产物。见[发版准备](release/RELEASE_READINESS.md)。

2026-12-23 统一任务线收口与 TAX-06 实测验收：自 `codex/n2-unified-integration@d087860` 建立本地统一集成线 `codex/n3-unified-integration`，依次非快进合入 `codex/month-review-import@2b5a345`（`f9b4eef`）与 `codex/tax-06-prompts-and-integration@c2899be`（已含 `codex/fix-deduction-dimensions@68bc24e`、`codex/agent-preset-tasks@3d4069e` 与 `TAX-06`），完成真实 stdio、12366/统一库公网站点、三代 `SKILL.md` 升级与 WorkBuddy/Claude Code/Codex CLI 隔离实测，并修复 3 处实测缺陷（`search_tax_kb` `category` 源说明、9 项税务工具省略 `target_id` 绑定配对目标、公开法规附件名防误触 `REDACTION_BLOCKED`）；完整保留 `main@b44f1f2`、`codex/n2-unified-integration@d087860` 及各特性分支与独立工作树作回退点，未推送或合入 `main`。先看[开发顺序](PRODUCT_BACKLOG.md#next-delivery)决定接哪项，再按本页核对提交归属。能力与限制见[实现状态](../IMPLEMENTATION_STATUS.md#agent-status)，历次验证见[变更日志](../CHANGELOG.md)。

2026-12-22 收尾。自 `codex/month-review-import@6c3c81c` 接续，AUTO-03B-5 至 8、AUTO-03C-1 至 6a 的本地开发及演练代码归档在 `17c3559`。后续文档提交同步状态。下方阶段记录保留当时的工作树情况。未推送、未合入 N2 或 `main`。

当时的稳定线为本地 `main@b44f1f2`。两条线均显示 1.0.0，发布时按已验收的稳定提交核对源码与前端资源，不从本开发目录取包。实际测试账套单张导入及独立读回仍待授权，不作为稳定线的新增验收要求。开发线如需撤销本批功能，可在核对后反向提交 `17c3559` 并同步更新文档，原公司资料和外部账套不随代码回退。

2026-12-22 AUTO-03C-6a 接续 `codex/month-review-import@6c3c81c`，本地 `main@b44f1f2`。保留已有 79 个修改、10 个未跟踪与 48 个忽略项。更新凭证编辑、离线核对、测试与构建产物。未提交或推送。

2026-12-22 [AUTO-03C-6](PRODUCT_BACKLOG.md#auto-03c) 接续 `codex/month-review-import@6c3c81c`，本地 `main@b44f1f2`。保留开工前 79 个修改、8 个未跟踪文件和 48 个忽略项。新增离线核对脚本及合成演练测试，未更改产品导出、账套配置或外部执行能力。未暂存、提交、推送或合并。

2026-12-22 [AUTO-03C-5](PRODUCT_BACKLOG.md#auto-03c) 接续 `codex/month-review-import@6c3c81c`，本地 `main@b44f1f2`。开工前 77 个已修改文件、6 个未跟踪文件和 48 个忽略项已保留。新增月末核查服务和共用清单组件，未暂存、提交、推送或合并。

2026-12-22 [AUTO-03C-4](PRODUCT_BACKLOG.md#auto-03c) 延续 `codex/month-review-import@6c3c81c`，本地 `main@b44f1f2`。保留开工前 75 个已改文件和 5 个未跟踪文件。增加人工科目建议服务及对应页面和回归，未暂存、提交、推送或合并。

2026-12-22 [AUTO-03C-3](PRODUCT_BACKLOG.md#auto-03c) 延续 `codex/month-review-import@6c3c81c`，本地 `main@b44f1f2`。保留开工前 73 个已改文件和 4 个未跟踪文件。新增银行凭证依据校验模块，未暂存、提交、推送或合并。

2026-12-21 [AUTO-03C-1/2](PRODUCT_BACKLOG.md#auto-03c) 接续 `codex/month-review-import@6c3c81c`，本地 `main@b44f1f2`。沿用该功能分支上凭证流水线和复核历史的开发现场，开工时 63 个文件已修改、4 个未跟踪，未清理或另行暂存。未提交、推送或合并。

2026-12-21 [AUTO-03B-8](PRODUCT_BACKLOG.md#auto-03b) 在 `codex/month-review-import@6c3c81c` 继续备份空间核查及业务界面内部编码整理。开工时已有 28 个修改文件和 2 个未跟踪文件，保留既有工作。未暂存、提交、推送或合并。

2026-12-21 [AUTO-03B-7](PRODUCT_BACKLOG.md#auto-03b) 在 `codex/month-review-import@6c3c81c` 接续配套文件备份、差异预览和确认恢复。保留开工前已有的 24 个修改文件与 1 个未跟踪的发布模块，未暂存、提交、推送或合并。

2026-12-21 [AUTO-03B-6](PRODUCT_BACKLOG.md#auto-03b) 沿用 `codex/month-review-import@6c3c81c` 上 AUTO-03B-5 的 22 项已有修改，补充中断核对、占用实测和大表基准。两阶段均在本地工作树，未提交、推送或合并。

2026-12-21 [AUTO-03B-5](PRODUCT_BACKLOG.md#auto-03b) 在 `codex/month-review-import@6c3c81c` 继续开发历史分页复用、写入中断核对和跨平台回归。改动在本地工作树，未提交、推送或合并。

2026-12-21 全量分支与 worktree 盘点并完成三处工作树的本地分步 DCO 提交（均未推送、未合并 `main` 或 N2）：主工作区 `codex/month-review-import` 自 `d087860` 按依赖拆分为 6 个本地提交（`b8b5bc8` 预览选字、`0cdcf65` 开票反查、`a4f2a57` 网银 PDF 与 L0 试算、`44546da` 月度核对/分摊/凭证流水线与大表保护、`79ec42b` Vue 前端构建与 E2E、本提交文档同步）；独立 worktree `codex/fix-deduction-dimensions` 完成 1 个提交（`68bc24e`）；独立 worktree `codex/agent-preset-tasks` 完成 3 个提交（`042c563` → `4c274ef` → `3d4069e`）。

2026-12-21 [AUTO-03B-4](PRODUCT_BACKLOG.md#auto-03b) 沿用 `codex/month-review-import@d087860` 上已有的凭证开发。新增大表基准与读写保护，已随上述分步提交落盘本地分支，未推送或合并。

2026-12-21 [AUTO-03B-3](PRODUCT_BACKLOG.md#auto-03b) 继续在 `codex/month-review-import@d087860` 开发。已在本地工作树接入分页与同名备份只读核查，保留原有变动，未暂存、提交或推送。

2026-12-21 在 `codex/month-review-import@d087860` 已有本地工作树上补充 [TAX-06](PRODUCT_BACKLOG.md#tax-06) 财税 MCP 固定提示词与双路检索设计，并整理同步待办、实现状态与分支进度（纯文档，完整保留既有跨表差异、历史恢复、月度核对、银行与凭证流水线未提交改动，未推送或合并）。

2026-12-21 跨表差异与历史恢复继续在 `codex/month-review-import@d087860` 的本地工作树开发，保留原修改，未推送或合并。

2026-12-20 凭证流水线、来源复核、异常处理和导出更正登记接续本地 `codex/month-review-import@d087860` 的已有未提交修改，仍在工作树，未推送或合并。

2026-12-19 核对本地分支，GitHub `main` 与本地 `main` 均指向 `b44f1f2`。其他远端状态沿用上次记录。先看[开发顺序](PRODUCT_BACKLOG.md#next-delivery)决定接哪项，再按本页核对提交归属。能力与限制见[实现状态](../IMPLEMENTATION_STATUS.md)，历次验证见[变更日志](../CHANGELOG.md)。

<details>
<summary>2026-12-15 抵扣修复与三客户端初步复核记录</summary>

- 在 `main@b44f1f2` 建立 `codex/fix-deduction-dimensions@68bc24e`（`company_deduction.py` `sheet.reset_dimensions()`），补齐抵扣表短范围自报导致漏读的修复与真实副本复核，见[抵扣清单与真实副本复核](MIGRATION_GAP_CHECKLIST.md#deduction-dimensions)。
- macOS ARM64 三客户端初步证据（临时用户配置经适配器预演/安装/移除并直启 stdio 验证 23 工具与订阅）：WorkBuddy 5.3.14 在独立目录拉起适配器子进程（未取得调用/审批/重启订阅证据）；Codex CLI 0.177.4 app-server 发现 23 工具与 1 资源并经管理接口验证拒绝与单次放行；Claude Code 专用代理停用，仅验证适配器与直连 stdio 协议。上述证据仍不替代真实桌面人工审批、重启订阅与双平台成品验收。

</details>

## 公开与本地基线

下表记录 #39 合并前的集成过程。「未合入」等说明仅指当时的状态。

| 范围 | Git 证据 | 结论 |
|---|---|---|
| 最新 v1 标签 | `v1.0.0@ba259c3` | 远端仅此 v1 标签。开发线[版本源](../src/invoice_hub/version.py)为 `1.2.0 / stable`，待发布 |
| 主线 | 本地与远端 `main@b44f1f2` | 比标签多两次提交，仅文档与截图。未含下列开发增量 |
| 本地 N0 | `codex/n0-unified-integration@fdda079` | 父提交 `f242ebd` 和 `a6456ef`。相对 main 领先 26 个提交，落后 0 个，含合并提交。未合入 main |
| 界面与设计 | `codex/n1-automation-agent-ui@6c929e5` | 自 N0 分为三次本地提交：自动化与 Agent 界面 `a5de715`、行业图谱原型与离线致谢 `0834610`、进度整理 `6c929e5`。未推送或合入 main |
| 电税只读后端 | `codex/be-p4-06-etax-readonly@c91abed` 起点 `codex/n2-unified-integration@d23c833` | 已通过独立复核与 4 项修复及精确路径收紧并合流至 `codex/n2-unified-integration@27a14b1`。未推送或合入 main |
| 电税只读前端 | `codex/be-p4-06-etax-frontend@00b7693` 起点 `codex/n2-unified-integration@27a14b1` | 接入本地公司电税只读工作台（主体绑定、七类离线快照、申报前逐栏分差与红灯阻断、回执预演与确认回写、超时/409 只读恢复），已随 `codex/v1.2-closure` 合流至 `codex/n2-unified-integration@15f5de6`。未推送或合入 main |
| v1.2 收口批次 | `codex/v1.2-closure@b1fd893`（含 `6db8c1d` 复核加固与 `b1fd893` 文档复盘）起点 `codex/be-p4-06-etax-frontend@00b7693` | 2026-12-15/16 完成 BUG-07/08/09、TAX-01 三字段与公司级笔记、AUTO-02 三模板/`credit_quota`/2 MiB 分卷、ENG-06 ruff+mypy 及 17 份文档复盘（并登记 `WS-15`），2026-12-16 按用户授权本地 DCO 提交并 `--no-ff` 合流至 `codex/n2-unified-integration@15f5de6`。未推送或合入 main |
| 税务三源与低门槛体验 | `codex/tax-kb-three-sources-and-ux`（基础本地提交为 `ca5cba5`，三源、皮肤与 TAX-02 收尾提交为 `46ab6a6`）起点 `codex/n2-unified-integration@15f5de6` | 2026-12-16 补齐总局法规库 `search5` 在线检索与 `.arc_cont` 正文提取、修复 36 省 9 位 `12366` 办税日历机关码与地市回退、新增 `scope=auto\|online\|local`、起始页顶部挂载月度办税日历并下调原欢迎区、侧栏新增直达按钮及降低知识库/AI 辅助解读与设置门槛，并登记预览复核待办 `TAX-03/04/05`。接续实现月历网格、六种排序、主源五栏目与 12366 两专项，补齐三源分页与动态正文。2026-12-17 接续 TAX-04，完成总局、江苏、上海应用内抽样，加入主题及指南目录、附件元数据、引文和缓存 v3。新增 HTTPS 连接复用、常用词管理和按原文地区复制。查询保留总局、江苏及 13 地直达，江苏网页明确提供北京参考。已在 `b9c0941` 合流 N2，未推送或合入 main |
| 开票前端 | `codex/be-p4-05-frontend` 起点 `codex/n2-unified-integration@4b846c5` | 已通过独立复核、微修视觉 QA 与合成 Chrome 回归并合流至 `codex/n2-unified-integration`。未推送或合入 main |
| 开票后端 | `codex/be-p4-05-part2@1ecd170` | 自 N0 本地提交 BE-P4-05 第 2 部分：本地核准档案、服务端计划、读回、暂存、确认回执、四态计划列表与同品目分批核销。未推送或合入 main |
| 本地 N3 统一集成线 | `codex/n3-unified-integration`（主工作区，起点 `codex/n2-unified-integration@d087860`） | 2026-12-23 依次非快进合入 `codex/month-review-import@2b5a345`（`f9b4eef`）与 `codex/tax-06-prompts-and-integration@c2899be`（含 `fix-deduction-dimensions@68bc24e`、`agent-preset-tasks@3d4069e` 与 `TAX-06`），汇合全部已提交开发线（29 项 MCP 工具 + 5 个只读 Prompts + WS-16/BANK-01/AUTO-03A/B/C），并完成 TAX-06 四阶段实站/协议/三客户端 CLI 验收与 3 处实测修复；保留各特性分支与 `N2@d087860` 作独立回退点，未推送或合入 `main` |
| 月度核对、银行与凭证流水线 | `codex/month-review-import@2b5a345`（起点 `codex/n2-unified-integration@d087860`，含 `6c3c81c`、`17c3559` 与 `2b5a345`） | 包含 [WS-16](PRODUCT_BACKLOG.md#ws-16)、[BANK-01](PRODUCT_BACKLOG.md#bank-01)（含 `bank_layout_preview`）、[AUTO-03A](PRODUCT_BACKLOG.md#auto-03-monthly-review)、[AUTO-03B](PRODUCT_BACKLOG.md#auto-03b)（1～8）及 [AUTO-03C](PRODUCT_BACKLOG.md#auto-03c)（1～6a）本地开发与隔离演练；已非快进合流至 `codex/n3-unified-integration@f9b4eef`，原分支保留作回退点，未推送或合入 `main` |
| 抵扣清单漏读修复 | `codex/fix-deduction-dimensions@68bc24e`（起点 `main@b44f1f2`） | `company_deduction.py` `sheet.reset_dimensions()` 实际单元格读取修复与单测，已随 `codex/tax-06-prompts-and-integration` 合流至 `codex/n3-unified-integration`，未推送或合入 `main` |
| Agent 预制任务 | `codex/agent-preset-tasks@3d4069e`（独立 worktree，起点早期 N2 `27a14b1`） | 四项只读预制快捷任务、设置页回执与客户端配置热更新（`refresh`）、网关重启工具目录刷新及 `docs/README.md` / `check_doc_sync.py`，已随 `codex/tax-06-prompts-and-integration` 合流至 `codex/n3-unified-integration`；原 worktree 暂保留以免影响常驻 `18766` 实例，未推送或合入 `main` |
| 财税 MCP 编排与集成 | `codex/tax-06-prompts-and-integration@c2899be`（独立 worktree，起点 `codex/n2-unified-integration@d087860`） | 依次合入抵扣修复与 Agent 预制任务并实现 `TAX-06`（MCP 只读 `prompts/list` & `prompts/get`、5 财税固定提示词、`invoicehub.get_tax_calendar`、三代兼容双路 `SKILL.md` 及前后端「试试这样用」）；已非快进合流至 `codex/n3-unified-integration`，原分支保留作回退点，未推送或合入 `main` |
| 本地 N2 | `codex/n2-unified-integration@d087860`，集成提交 `b9c0941` 之后补充状态说明 | 由 `codex/n1-automation-agent-ui@6c929e5` 依次非快进合流 `codex/be-p4-05-part2@1ecd170`、`codex/cost-09-wave1-backend@d7a61f2`、`codex/cost-09-wave2-frontend@89fe8a8`、`codex/app-icon-and-hide-skins@e94671d`、`codex/be-p4-05-frontend@f204306`、`codex/be-p4-06-etax-readonly@c91abed`、`codex/v1.2-closure@b1fd893`（含 `codex/be-p4-06-etax-frontend@00b7693`）及 `codex/tax-kb-three-sources-and-ux@46ab6a6`，保留各特性分支作为回退点。未推送或合入 main |
| 成本后端波次 1 | `codex/cost-09-wave1-backend@d7a61f2` | 已合入 `codex/n2-unified-integration@bda9d80`，父提交为 `3eb7b87` 和 `d7a61f2` |
| 成本界面波次 2 | `codex/cost-09-wave2-frontend@89fe8a8` | 已合入 `codex/n2-unified-integration@d5c0139`，装饰皮肤样式权重与窄屏抽屉缺陷（`BUG-09`）已随 `codex/v1.2-closure` 合流 N2。未推送或合入 main |
| 皮肤隐藏与双端图标 | `codex/app-icon-and-hide-skins` 起点 `d5c0139` | 已合流至 `codex/n2-unified-integration`；两款装饰皮肤的 BUG-09 隔离恢复已随 `codex/v1.2-closure` 合流 N2（工作区蒙版/立绘重设计记入 `WS-15`）。未推送或合入 main |

## 已进入 N0 的提交

| 功能 | 可追溯提交 |
|---|---|
| 原生设置、库存与开票、关于与脱敏 | `3c9d22a` → `615233a` → `cce1855` |
| 隔离启动诊断、SFTP 凭据、公司只读绑定 | `48aaef4`、`98b4459` / `9c6ac34`、`72728b1` |
| 工程检查、成本公共函数、可靠游标协议 | `3947aea`、`7f824af`、`6d60f64` |
| 开票规则与税务知识库基础 | `89be7d7` → `26a6968`。此后分成下列两路 |
| 工作区与成本 | `111112b`、`5ad0a1d`、`6eb4755`、`61b6a96`，再到双模板 `393a4a2`、全局笔记和单票桥接 `f242ebd` |
| 网关与税务 MCP | 配对及策略 `fc360ee`、事件审计 `93ef098`，经 `a6456ef` 汇入税务工具、审批卡与草稿精确读回校验 |

`codex/agent-02-events-audit` 和 `codex/post-v1-backend-integration` 已是 N0 祖先，核对时两处无待提交改动。无需从旧分支重建网关或再合一次。早期 `codex/ws-07-company-registry` 工作区另有本地差异，不属于这两条接续线。

## 继续前复核

```sh
git status --short --branch --ignored
git worktree list
git ls-remote origin refs/heads/main 'refs/tags/v1*'
git rev-list --left-right --count HEAD...origin/main
git log --oneline --graph main..HEAD
```

先核对各工作区未跟踪文件和差异。后续改动以已核实的 `main` 为起点，保留各阶段验证范围，遵循[交接协议](AGENT_HANDOFF.md)。

**macOS 隔离 HOME**　v1.0.0 DMG 通过离线验包。带 quarantine 的复制件被 Gatekeeper 终止，启动命令返回 0 仍未取得隔离 health。见[发行缺口](MIGRATION_GAP_CHECKLIST.md#发布缺口)。

## 历史定位

下列记录只供追溯。旧候选、收据和验证不用于新版本放行。精简前的分支清理记录与候选目录索引可用 `git show fdda079:docs/BRANCH_STATUS.md` 查阅。

<details>
<summary>2026-11-17 工作区 P1–P3 拆分与独立快照验证</summary>

### 工作区 P3 第 1—6 项（2026-11-17）

起点为已整理的 `codex/workspace-p2@36f8dfaf655622afff2457f49ac0de4aafc990b0`，稳定本地/远端 main 开工核验为 `ee0f2c2557d2b2a3640e9c00d9b8241581db4409`。同目录分支 `codex/workspace-p3`，无新 worktree。保留起点无关 `pelican-bicycle.html` 与全部既有 ignored 配置/运行资料。只做 P3 第1—6项，WS-08/09另做；本地提交不推送、不合并、不打包，不将源码验收当作已发布能力。

按依赖顺序拆为六个本地 DCO 提交，固定账号先于逐文件识别。共享文件按代码块拆分，每项从暂存区导出独立源码快照检查，不使用最终工作区替代中间提交测试；前端变更各自生成对应 Vite 资源。

| 提交 | 内容 | 独立快照验证 |
|---|---|---|
| `d37a627` | B7.2 手填固定账号、预览绑定与私有档案 | 后端 46、Vitest 103、类型检查/构建 |
| `ed2515b` | B7.1 逐文件识别、页脚、有界读取与缓存 | 后端 58、Vitest 103、类型检查/构建 |
| `fcf33e6` | B7.3 CLI/凭证生成与公司自定义银行目录 | 后端 71；沿用上一提交前端 |
| `d341e48` | WS-10 凭证分录结构、库存/社保界面与懒加载 | 后端 52、Vitest 106、类型检查/构建 |
| `c1f468d` | B8.1 税费展示、候选来源与人工复核门禁 | 后端 49、Vitest 107、类型检查/构建 |
| 本节所在提交 | ENG-05 合成 FastAPI/Chromium 与最终文档 | 全量后端 1145、16 跳过、24 subtests；Node 37；真实浏览器切片通过 |

最终源码另通过定向 Ruff、compileall、文档契约/本地链接与 diff 检查；浏览器覆盖映射保存/断链、凭证增删保存重读、税费展开、浅深色/390px/无皮肤，零控制台错误。未覆盖真实默认配置、正式 Windows BAT、正式入口前台拉起、系统原生选择器、Tauri 宿主或打包成品。5 条 SWIG 弃用警告及 Vite 运行时解析字体提示仍存在；功能分支 pre-commit 钩子仅在 main/master 执行，本轮手工运行上述检查。

### 工作区 P1/P2 按风险拆分提交（2026-11-17）

用户要求把 `codex/workspace-p2@ab9d4b8` 上积累的前序工作区、P1、P2 未提交工作按风险拆分提交，并要求每个提交完整。按“风险分组 + 依赖顺序”本地提交，混合文件按代码块分入对应提交；每个代码提交都在临时 worktree 的独立检出上跑过后端全量测试。未推送、未开 PR、未合并 `main`。

| 提交 | 风险 | 内容 | 独立检出验证 |
|---|---|---|---|
| `8e6478e` | 低 | 前端设计标准、服务器链接设计与原型 | 纯文档 |
| `dcc66ac` | 低 | P1/P2 契约、架构地图、规则、待办与 P3 规划文档 | 后端全量通过 |
| `057efa0` | 最高 | B6：成本投影、monitor、后台同步改读公司自己的开具来源 | 后端 1022 通过 |
| `4d7af81` | 高 | 公司工作区后端 B1—B5、B7、B8（写公司资料夹）及 WS-02 目录保护回归 | 后端 1109、Node 30 通过 |
| `28e2a8c` | 中 | 经典页皮肤隔离与嵌入资源、首页项目列、成本页身份只读胶囊 | 后端 1124、Node 37 通过 |
| `4a0e6d3` | 中低 | Vue 工作区按原型重建并接入 P1/P2（含构建产物） | 后端 1124、Node 37、Vitest 102、类型检查通过；重新构建与提交产物一致 |
| `a07ceb2` | 高 | Tauri 原生拖入放行 Vue 临时识别页 | Rust lib 56 通过（含拖入判定）；4 项本机回环套接字测试见下 |

- 改写记录：首轮拆分漏看四个未跟踪文件（状态清单被截断），曾以两个补漏提交追加。用户 2026-11-17 要求提交完整后，在本地未推送范围内重放：嵌入资源并入 `28e2a8c`，目录保护测试并入 `4d7af81`；最终树与首轮补漏后的树逐字节相同。首轮提交保留在本地备份分支 `backup/workspace-p2-split-20261117`，确认无误后可删除。
- Rust：使用本机已有的固定工具链 1.85.0 与离线 crate 缓存运行 `cargo test --lib --offline`。`host_rpc` / `local_http` 的 4 项真实回环套接字测试在本机会话中连接 127.0.0.1 被系统拒绝（`Operation not permitted`，脱离沙箱同样被拒，Python 最小回环连接亦失败），属执行环境限制；这些文件本轮未改，需在普通终端复跑。

</details>

<details>
<summary>2026-09 双平台预览批次与收据</summary>

### 优化版 1 来源与发布（2026-09-10）

Windows 来源分支 `codex/windows-alpha2-release-source` 已取得，精确提交 `0d5239f113ac5017174fbbf09dd30817ebeed432`，与两端制品收据一致；此前缺少对象的阻塞已经解除。发布源码固定在 `v0.3.0-alpha.2-opt.1`，内嵌产品版本仍为 alpha.2，核心身份 `0f41b453964c635dc6d0623c98d7abffef8614f6d65709853da877d7733b53b0`。

主线集成使用 `codex/opt1-release-integration`；原文档分支 `codex/alpha2-opt1-release-docs` 与准备分支 `codex/alpha2-optimized-release` 保留。两份原始 Windows 提交缺少 DCO，集成分支使用带来源记录和签署的新提交，文件树与已核验版本一致，原始提交及已发布 Tag 不改写。构建时的源码是干净 detached commit，后续文档变更不进入该制品。既有未跟踪文件与本机运行态已恢复保留；Windows 交接文档中的 stash 仅表示交付方历史，不与 Mac 本机状态混同。

Mac DMG 为 `169041824` bytes，SHA-256 `c9076f464e8544391314eda0bd277aee047ba27623f572c265d1d91e8e7cd6da`；Windows ZIP 为 `114288563` bytes，SHA-256 `85284a9d0024da1c50c81fa011b21c802429db3b1ad7c5de0a666de290eec461`。10 项发布输入位于 ignored 的 `dist/candidates/20260910-alpha2-opt1-release/`，Mac 原始 App、离线/原生 OFD/正常启动报告位于 `dist/candidates/20260910-alpha2-opt1-macos-0d5239f/`。这些文件保留供发布复验和回退，不作为源码提交。

[优化批次发布页](https://github.com/FallenStudio/InvoiceHub/releases/tag/v0.3.0-alpha.2-opt.1)已公开，10 项资源的服务器哈希核对一致；旧 alpha.2 不覆盖。Mac 已通过离线、包内 OFD 两页及正常配置的 ready/资源/monitor 验收，隔离 HOME 自动验收未通过的限制继续披露。

### 初版 alpha.2 候选（2026-09-08）

当时从精确 `main@55a59870630198b7b8b055b85decfaa5bb360db6` 构建了 macOS arm64 alpha.2 preview 候选：

- 候选目录：`dist/candidates/20260908-macos-main-55a5987/`
- 产物：`InvoiceHub-v0.3.0-alpha.2-macos-arm64-preview.app`、`.dmg` 和 `build-receipt.json`
- `source_commit`：`55a59870630198b7b8b055b85decfaa5bb360db6`
- `core_build_id`：`c081eb0348cc3f1d8192b5e243b65877ca7650147dad86bd480468838716c2bf`
- DMG：`109535179` bytes，SHA-256 `21715661a3bffa48e8afd0034a81eb975758280f3a6ed6d2356d982ec5607298`
- 模式：public-preview ad-hoc、未公证、host updater disabled；finalized receipt verifier 已通过

包内源码/web/website 与精确 Git 源码逐字节一致，build/package/runtime identity、锁、Python 3.14.6 导入探针和 App/DMG 签名通过。隔离 HOME smoke 尚未通过；所有者已明确接受这一缺口并授权发布预览。实际默认配置验收与离线检查分别记录，不冒称隔离烟测、Developer ID 或公证已通过。

本轮已收到与 Mac 同源的 Windows x64 portable 候选及其 SHA sidecar、build receipt。receipt 记录 `source_commit=55a59870630198b7b8b055b85decfaa5bb360db6`、`core_build_id=c081eb0348cc3f1d8192b5e243b65877ca7650147dad86bd480468838716c2bf`、ZIP 大小 `58040173` bytes、SHA-256 `f7c03a502d06d19faa61ee5f9ed859c4da3f57c6789f52014dec3fd4005a6ff3`，类型为 unsigned portable，`updater_enabled=false`。Windows 完整包由用户说明已验证后交付；本机独立静态验包和收据/实际 ZIP SHA-256 核对通过，不把本机检查描述为 Windows 真机运行验收。后续双平台候选使用同一 source/core 身份闭合。

`v0.3.0-alpha.2` Tag 已按所有者确认，从旧提交调整到本轮双端共同源码；注释 Tag 对象为 `ffdfa9361115a4948f7592ec9a1b2c2cb88c2c52`。[公开 Pre-release](https://github.com/FallenStudio/InvoiceHub/releases/tag/v0.3.0-alpha.2) 已发布 8 项资源；服务器大小和 SHA-256 均匹配本地清单，8 项公开资源重下载复验也全部一致。本次 Tag 发布操作未改动 main、其它 Tag 或更新 Feed；README 文档随后通过独立提交更新主线。

</details>
