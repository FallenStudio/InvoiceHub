# v1.0.0 后后端分阶段开发规格（交给 Codex 逐票实施）

- 状态：**设计与任务开工规格，不代表已实现能力**（2026-12-03 基于仓库实时基线及已核查设计文档整理）。现行已实现能力仍以源码、测试、[实现状态](../IMPLEMENTATION_STATUS.md) 与对应[功能规则](architecture/AGENT_TASK_MAP.md#quick-lookup)为准。
- 关联规划来源：[产品待办总览](PRODUCT_BACKLOG.md#next-delivery) · [工作区原型后端规格（前序已完成样本）](WORKSPACE_PROTOTYPE_BACKEND_SPEC.md) · [开发架构总入口](DEVELOPMENT_ARCHITECTURE.md) · [文件地图](architecture/FILE_MAP.md)。

---

## 一、实时基线与派单边界（Codex 开工前必核）

### 1.1 当前 Git 基线与在途分支脉络

1. 公开主线 `main` / `origin/main` 位于 `b44f1f2`（`v1.0.0`）。
2. 本地 `codex/ws-14-about-and-redaction` 分支（`HEAD = cce1855`）已在 `b44f1f2` 之上按顺序提交了 3 个功能阶段：
   - `3c9d22a`（`Stage 0`）：`WS-13` 原生 Vue 设置中心、防套娃四层护栏、常驻吸底横向滚动条及后续路线/设计文档；
   - `615233a`（`Phase 1`）：`COST-08` 成本 V2「库存与开票」四态核销引擎（`src/invoice_hub/services/cost_reconciliation.py`）与 `COST-05` 单行合同价偏差对照；
   - `cce1855`（`Phase 2` 首项）：`WS-14` 支持包确定性脱敏管道（`diagnostics.py::SupportPackageRedactor`）与「关于与更新」离线只读弹窗文档（`src/invoice_hub/about_documents.py`）。
3. **分支起点门禁**：上述 3 个本地分支提交尚未推送远端或合并 `main`。Codex 开新票前，须由仓库所有者确认是**先评审合并到 `main` 后从 `main` 切分支**，还是**显式基于 `cce1855` 切分支继续**；不得私自执行 `git push`、`git merge main` 或 `git rebase`。

### 1.2 明确不列入本规格编码队列的事项

- **已完成编码、待真机/真实副本验收的清单**：`BUG-01`、`BUG-03`、`BUG-04`、`BUG-05`（核心已修，仅剩余按销售方科目映射扩展项保留进 `BE-P2-03`）、`BUG-06`、`ENG-10` 以及[迁移缺口清单](MIGRATION_GAP_CHECKLIST.md#ws-real-acceptance)剩余 22/37 项真实业务核验，**不作为重复编码修复任务派发**。
- **继续暂缓项**：`AGENT-03`（Agent L1/L2 写工具及应用内审批）与 `FEEDBACK-01`（公网反馈中转服务上线与实网验收）维持暂缓，待只读与核心流程稳定后再另行排期。

---

## 二、全局后端工程铁律（每票通用，违者退回）

1. **`AppState` 薄组装根守护**：[test_appstate_service_wiring.py](../tests/test_appstate_service_wiring.py) 严格锁定 `AppState` 的公开方法集合，**禁止向 `AppState` 新增转发门面方法**。
   - 跨模块/常驻核心领域服务作为 `AppState` 实例属性装配，通过 `lambda` 动态读取 `self.active_profile` 与 `self.config`，并登记至 `test_appstate_service_wiring.py::SERVICES`；
   - 独立子系统（如 `sources`、`temporary`、`feedback`、`agent_gateway`、`tax_kb`）挂载到 `app.state.<service>`，并在 [api/app.py](../src/invoice_hub/api/app.py) `lifespan` 中显式关闭回收，不膨胀 `AppState`。
2. **Python 3.14 并发导入与路由约束**：保留 [api/app.py](../src/invoice_hub/api/app.py) 入口对 `invoice_hub.bookkeeping` 的预导入；新 HTTP 接口放入独立路由模块 `src/invoice_hub/api/routes/<domain>.py` 并在 `create_app()` 注册；浏览器写端点强制调用 `_require_same_origin_write`，绝不为非浏览器通道放宽同源保护。
3. **四层存储与数值铁律**：
   - `SQLite`（`invoice_hub.db`）只允许存任务、事件、设置与有界缓存，**绝不做发票主存储**；
   - 远程只读来源零写回，`objects/` 缓存目录不是 `watch_dir`，绝不切换活动 `monitor`；
   - 所有金额、税率、数量一律使用十进制字符串入 Python `Decimal`，前端不做公式计算；未知一律返回 `null` 并给阻塞原因，严禁冒零（**宁可空，不要脏值**）。
4. **写链路四步闭环**：所有涉及目录、人工状态、暂存落盘或导出的写操作必须执行：**零写预演（生成确定性 `preview_hash` / `plan_hash`）→ 按顺序加锁（进程内领域锁 → 跨进程 `MonitorState.sync_write_lock` / `bookkeeping_write_lock`）→ `lstat` 无符号链接越界复核 + `revision` CAS（冲突返回 `409`）→ `atomic_write_json`（损坏原文件保留并拒写，绝不当空字典覆盖）**；前端响应超时或 `503` 时只做只读查询恢复，禁止自动重试写接口。
5. **脱敏与仓库净化**：源码、默认配置、设计示例与测试夹具严禁出现真实客户名称、税号、银行账号、凭据、本机绝对路径或大批量抓取的税法全文数据库文件。
6. **单票收尾硬门禁**：
   - 运行专项测试 + 相邻回归 `pytest` + `pytest tests/test_appstate_service_wiring.py tests/test_development_documentation.py`；
   - 运行 `.venv/bin/ruff check src tests scripts` + `.venv/bin/python -m compileall -q src tests` + `git diff --check`；
   - 同步更新 `CHANGELOG.md`（中文 `## 未发布`）、`IMPLEMENTATION_STATUS.md`、[产品待办](PRODUCT_BACKLOG.md)及命中的 `docs/architecture/` 专题（尤其是新路由同步 `INTERFACES_AND_FLOWS.md`、新文件同步 `FILE_MAP.md`、数据模型同步 `DATA_AND_ALGORITHMS.md`、新不变量同步 `COMMENT_RATIONALE_MAP.md` 与对应 `rules/*.md`）；
   - 使用显式文件清单暂存提交（禁止 `git add .`），英文祈使句提交信息并带 DCO `Signed-off-by`，收尾按 [AGENTS.md](../AGENTS.md) 披露 `git status --short --ignored` 与未覆盖项。

---

## 三、分波次依赖拓扑与工单总表（`Wave A → Wave D`）

遵循 `v1.0.0` 上线后已确认顺序 `1 (COST-08，已完成) → 6 (Phase 2) → 3 (Phase 3) → 2 (Phase 4) → 4 || 5 (Phase 5 双轨)`；其中已于 2026-12-03 将税务公开知识库（`TAX-01` / `TAX-02`）由“全量离线 SQLite 整包”修订为**“联网优先按需访问 + 适量有界离线缓存”**。

```mermaid
flowchart LR
    subgraph WA["Wave A · Phase 2 余项 (v1.0.x / v1.1.0)"]
        P2_01["BE-P2-01\nmacOS 隔离 HOME 烟测修复"]
        P2_02["BE-P2-02\nENG-11 Windows 安装器改造"]
        P2_03["BE-P2-03 (可拆分)\nENG-06 / 成本去重 / BUG-05余项"]
    end
    subgraph WB["Wave B · Phase 3 (v1.1+)"]
        P3_01["BE-P3-01\nWS-09 系统凭据库 + SFTP 认证"]
        P3_02["BE-P3-02\nWS-09 跨模块只读代际绑定"]
        P3_03["BE-P3-03\nWS-08 可靠变更游标与日志"]
        P3_01 --> P3_02 --> P3_03
    end
    subgraph WC["Wave C · Phase 4 (v1.2)"]
        P4_01["BE-P4-01\nAGENT-01 MCP网关/CLI/策略"]
        P4_02["BE-P4-02\nAGENT-02 事件订阅与审计"]
        P4_03["BE-P4-03 (可并行)\nTAX-01 K1 联网优先+有界缓存"]
        P4_04["BE-P4-04\nTAX-02 K2 税务 L0 MCP 工具"]
        P4_05["BE-P4-05 (纯规则可提前并行)\nAUTO-02 开票规则+模板+暂存"]
        P4_06["BE-P4-06\nAUTO-04 电税只读对照与红灯"]
        P4_01 --> P4_02
        P4_01 --> P4_04
        P4_03 --> P4_04
        P4_01 --> P4_05 --> P4_06
    end
    subgraph WD["Wave D · Phase 5 双轨 (v1.2+)"]
        P5A_01["BE-P5A-01\n税务确定性引擎 D0-D5"]
        P5A_02["BE-P5A-02\nTAX-01 K3 轻量云端索引/预解读"]
        P5B_01["BE-P5B-01\nBANK-01 通用版式/回单收口"]
        P5B_02["BE-P5B-02\nBK-01 通用导出 + COST-07"]
        P5B_03["BE-P5B-03\nOCR-01 社保截图与凭据衔接"]
        P5B_04["BE-P5B-04\nAUTO-03 双准则/四方勾稽/沙箱"]
        P5B_05["BE-P5B-05\nAGENT-04 辅助导入与纠错"]
        P5B_01 --> P5B_05
    end
    WA --> WB --> WC
    P4_03 --> P5A_01
    P4_03 --> P5A_02
    P4_02 --> P5B_05
    P4_06 --> P5A_01
```

| 票号 | 阶段与待办 | 优先级 | 前置依赖 | 可否并行 | 建议分支名 |
|---|---|---|---|---|---|
| `BE-P2-01` | Phase 2 · macOS 预览包隔离 `HOME` 烟测 | P1 | 无 | 独立 | `codex/fix-macos-preview-smoke-home` |
| `BE-P2-02` | Phase 2 · `ENG-11` Windows 单文件安装器 | P2 | 无 | 独立 | `codex/eng-11-windows-installer` |
| `BE-P2-03` | Phase 2 · `ENG-06` / 成本去重 / `BUG-05` 余项 | P2/P3 | 无 | 独立（按子项拆分） | `codex/p2-backend-hygiene` |
| `BE-P3-01` | Phase 3 · `WS-09` 系统凭据库与 SFTP 认证 | P1 | 无 | 可与 Wave A 并行 | `codex/ws-09-sftp-credentials` |
| `BE-P3-02` | Phase 3 · `WS-09` 跨模块只读代际绑定 | P1 | `BE-P3-01` | 接 `P3-01` | `codex/ws-09-source-bindings` |
| `BE-P3-03` | Phase 3 · `WS-08` 可靠变更游标与事件日志 | P2 | `BE-P3-02` | 接 `P3-02` | `codex/ws-08-change-cursor` |
| `BE-P4-01` | Phase 4 · `AGENT-01` MCP 网关/CLI/策略/适配器 | P1 | 无 | 独立底座 | `codex/agent-01-mcp-gateway` |
| `BE-P4-02` | Phase 4 · `AGENT-02` MCP 事件订阅与审计 | P1 | `BE-P4-01` | 接 `P4-01` | `codex/agent-02-events-audit` |
| `BE-P4-03` | Phase 4 · `TAX-01` K1 联网优先+有界缓存底座 | P1 | 无 | **可与 `P4-01` 并行** | `codex/tax-01-kb-runtime` |
| `BE-P4-04` | Phase 4 · `TAX-02` K2 税务知识与画像 MCP 工具 | P1 | `BE-P4-01` + `BE-P4-03` | 合流后做 | `codex/tax-02-mcp-tools` |
| `BE-P4-05` | Phase 4 · `AUTO-02` 开票业务层/官方模板/暂存 | P1 | 纯规则无依赖；MCP 态接 `P4-01` | **纯规则可并行** | `codex/auto-02-invoicing-core` |
| `BE-P4-06` | Phase 4 · `AUTO-04` 电税只读对照与异常红灯 | P1 | `BE-P4-01` + `BE-P4-05` | 接 `P4-05` | `codex/auto-04-etax-readonly` |
| `BE-P5A-01` | Phase 5A · 税务确定性引擎 `D0–D5` | P1 | `BE-P4-03` + 规则人工签署 | 5A 主线 | `codex/tax-workbench-d0-d5` |
| `BE-P5A-02` | Phase 5A · `TAX-01` K3 轻量云端索引/预解读生成 | P2 | `BE-P4-03` | 5A 支线 | `codex/tax-01-kb-index-builder` |
| `BE-P5B-01` | Phase 5B · `BANK-01` 通用对账单与回单收口 | P1 | 无 | 5B 支线 | `codex/bank-01-layout-receipts` |
| `BE-P5B-02` | Phase 5B · `BK-01` 通用导出收口 + `COST-07` | P1/P2 | 无 | 5B 支线 | `codex/bk-01-generic-export` |
| `BE-P5B-03` | Phase 5B · `OCR-01` 社保截图与凭据衔接 | P2 | `BE-P3-01` | 5B 支线 | `codex/ocr-01-payroll-capture` |
| `BE-P5B-04` | Phase 5B · `AUTO-03` 双准则/四方勾稽/演练沙箱 | P1 | `BE-P4-05` | 5B 主线 | `codex/auto-03-pro-accounting` |
| `BE-P5B-05` | Phase 5B · `AGENT-04` 辅助导入与实例纠错 | P2 | `BE-P4-01/02` + `BE-P5B-01` | 5B 收口 | `codex/agent-04-assist-import` |

---

## 四、Wave A（Phase 2 收尾）详细开工规格

### `BE-P2-01` 修复 macOS 预览包隔离 `HOME` 自动烟测（P1）

- **必读文档**：[RELEASE.md](architecture/rules/RELEASE.md) · [TAURI_HOST.md](architecture/rules/TAURI_HOST.md) · [BRANCH_STATUS.md](BRANCH_STATUS.md)（隔离 `HOME` 记录段）。
- **已核实源码锚点**：
  - `src-tauri/src/backend.rs` 的 `desktop_state_paths()` 已读取 `env::var_os("HOME")` 并经 `desktop_state_paths_for()` 拼接 `Library/Application Support/InvoiceHub`；
  - `scripts/dev/tauri_public_preview_smoke.py` 的 `_launch_via_launch_services()` 使用 `open -n -W -g --env HOME=<sample.home> ...`。最小无业务 App 在同参数下曾正确收到隔离 `HOME`，但完整 `InvoiceHub.app` 未能在隔离 `HOME` 下给出 `health`（曾观察到后端使用真实 `Application Support`）。
- **排查与改动范围**：
  1. 排查 `src-tauri/src/main.rs` 中 `tauri-plugin-single-instance` 是否基于固定 Bundle ID 在系统级跨不同 `HOME` 路由到了本机已有桌面实例；如是，排查如何仅在测试允许边界内区分单实例锁作用域或诊断退出原因（绝不破坏正式用户的同用户单实例防双开保护）；
  2. 核查 `src-tauri/src/backend.rs` 启动探测日志（`startup_probe.log`）与 `scripts/dev/tauri_public_preview_smoke.py` 的隔离探测时序、旧实例预检和异常退出诊断。
- **硬边界**：严禁绕过 LaunchServices 改直跑 `Contents/MacOS`；严禁删除 quarantine 属性；严禁读写用户真实 `~/Library/Application Support/InvoiceHub`。
- **最低验收**：`pytest tests/test_tauri_public_preview_smoke.py tests/test_tauri_lifecycle_contract.py` + `cargo test --manifest-path src-tauri/Cargo.toml` + 实际对 macOS preview DMG 跑通 `tauri_public_preview_smoke.py` 并验证 `health.runtime_dir` 严格位于隔离临时目录。

### `BE-P2-02` Windows 单文件安装器构建与验包改造（`ENG-11`，P2）

- **必读文档**：[RELEASE.md](architecture/rules/RELEASE.md) · [WINDOWS.md](architecture/rules/WINDOWS.md) · [PRODUCT_BACKLOG.md](PRODUCT_BACKLOG.md#eng-11)。
- **改动落点**：
  1. `src-tauri/tauri.windows-preview.conf.json`：配置 NSIS `SimpChinese` 简体中文语言包、`installMode: currentUser`（安装至 `%LocalAppData%\Programs\InvoiceHub\`），并支持可切换的 WebView2 安装模式（对比 `offlineInstaller` 与轻量 `downloadBootstrapper` 体积策略）；
  2. `scripts/dev/tauri_windows_preview_stage.py`、`scripts/dev/tauri_windows_public_preview.ps1` 与 `docs/release/WINDOWS_PUBLIC_PREVIEW_CONFIG.json`：解耦 SignPath 双签名硬依赖，新增显式无签名本地验包模式，并在 `receipt` 如实输出 `signed=false` / `uninstall_signed=false`；
  3. 安装/卸载 NSIS 钩子：覆盖安装前检测并优雅停止正在运行的 `InvoiceHub.exe` 与独立 `monitor` 守护进程，卸载默认保留 `%LOCALAPPDATA%\InvoiceHub\` 用户数据目录。
- **最低验收**：`pytest tests/test_tauri_windows_portable.py tests/test_release.py tests/test_sbom.py`（补齐无签名 vs 双签名 receipt 契约、反向平台包拒绝）；未在真实 Windows 10/11 执行安装/升级/卸载回归前不得宣称成品实机通过。

### `BE-P2-03` 质量收口与技术债小票（P2/P3，按子项独立提交）

1. **`ENG-06` 静态检查扩容**：在 `pyproject.toml` 分批开启 `ruff` `E7` 与精选 `B` 规则，单独以**纯格式化零行为变化提交**交付；
2. **成本参考双处维护收敛**：在保持 v1 与 V2 行为逐字节一致前提下，将 `projections/cost_analysis.py` 与 `projections/costs.py` 重复的分组/状态归一公式收敛为纯函数 helper；
3. **`BUG-05` 科目映射余项（按授权样本）**：`services/company_inventory.py` 对接 `凭证/科目映射.json` 中已确认改记非库存科目的销售方排除逻辑，复用 `bank/vouchers.py` 同一判定。

---

## 五、Wave B（Phase 3：服务器链接深化与增量游标）详细开工规格

### `BE-P3-01` 系统凭据库不透明句柄与 SFTP 密码/密钥认证（`WS-09`，P1）

- **必读文档**：[SERVER_CONNECTION_AND_CACHE_DESIGN.md](SERVER_CONNECTION_AND_CACHE_DESIGN.md)（§0、§2、§5） · [TAURI_HOST.md](architecture/rules/TAURI_HOST.md) · [MONITORING.md](architecture/rules/MONITORING.md)。
- **当前源码锚点**：`src/invoice_hub/services/sources.py` 中 `capabilities.password` 固定为 `False`；`src/invoice_hub/storage/source_adapters/sftp.py` 仅支持已解锁 `SSH Agent`；`src/invoice_hub/platform/host_rpc.py` 与 `src-tauri/src/host_rpc.rs` 尚无凭据命令。
- **实现设计**：
  1. **Tauri 宿主凭据库**：新增 `src-tauri/src/credentials.rs`，并在 `src-tauri/src/host_rpc.rs` 扩展 `HostRpcCommand`（`credential_put` / `credential_get` / `credential_delete` / `credential_has`），按平台调用 macOS Keychain 与 Windows Credential Manager，以命名空间 `InvoiceHub.source.<credential_id>` 隔离。**仅向经 Bearer Token 鉴权的后端进程暴露，严禁向 WebView 暴露或写进日志**。
  2. **Python Host RPC 客户端**：扩展 `src/invoice_hub/platform/host_rpc.py` 封装上述 4 个固定 enum 命令；在非 Tauri 浏览器模式下返回结构化 `credential_store_unavailable` 错误，**严禁降级为明文落盘保存密码/私钥到 `config/` 或 `sources.json`**。
  3. **来源模型与路由**：
     - `SourceProfile` 新增 `auth_mode: "ssh_agent" | "credential_password" | "credential_key"` 与不透明 `credential_id`；所有 `GET /api/v1/sources*` 只返回 `auth_mode` 与 `has_credential: bool`，绝不回显秘密内容；
     - `src/invoice_hub/api/routes/sources.py` 新增 `PUT /api/v1/sources/{sid}/credential`（经 `_require_same_origin_write`）与 `DELETE /api/v1/sources/{sid}/credential`（删除来源同步清理系统凭据）。
  4. **SFTP 适配器安全交接**：`services/source_worker.py` 与 `storage/source_adapters/sftp.py` 支持通过仅当前进程可读的 `SSH_ASKPASS` 匿名管道或临时 `0600` 私钥文件（进程退出 `finally` 立即清除）完成认证；**严禁将秘密放入命令行参数、子进程持久环境变量、支持包或错误文案**。认证失败立即返回 `auth_required` 且不自动重试。
- **最低验收**：`pytest tests/test_tauri_host_rpc.py tests/test_server_sources.py tests/test_sftp_source.py tests/test_ws14_about_and_redaction.py` + `cargo test --manifest-path src-tauri/Cargo.toml`（覆盖存入/替换/吊销/非 Tauri 拒写/诊断包零泄漏）。

### `BE-P3-02` 统一只读代际快照适配层与公司模块绑定（`WS-09` §12，P1）

- **必读文档**：[SERVER_CONNECTION_AND_CACHE_DESIGN.md](SERVER_CONNECTION_AND_CACHE_DESIGN.md)（§6、§8、§12） · [COST_ANALYSIS.md](architecture/rules/COST_ANALYSIS.md) · [BOOKKEEPING.md](architecture/rules/BOOKKEEPING.md)。
- **实现设计**：
  1. **只读绑定适配层（新建 `src/invoice_hub/services/source_binding.py`）**：定义 `ReadOnlyProjectionSnapshot` 数据协议（`source_kind: "local" | "server_source"`、`source_id`、`binding_revision`、`generation`、`last_complete_at`、`last_verified_at`、`snapshot_state`、`coverage`、`items`、`cost_rows`、`read_only: true`）；扩展 `SourceProfile.binding` 支持 `{company_id, role, scope_parent_id, binding_revision}`，并禁止同公司同角色绑定冲突。
  2. **薄组装注入**：在 `src/invoice_hub/api/app.py` 将 `SourceService` 只读绑定查询闭包注入 `CompanyViewService`（不向 `AppState` 新增方法，保 `test_appstate_service_wiring.py` 全绿）。
  3. **跨模块只读消费**：
     - `services/company_views.py`：`company_directories` 与 `directory_invoices` 支持消费已绑定远程来源的完整代际与新鲜度元数据；**严禁把 `objects/` 缓存伪装为 `watch_dir`、严禁切换活动 `monitor`、严禁触发本机 `CompanyDataRefreshService` 扫盘**；
     - `services/company_ledger.py` 与 `services/company_projects.py`：同一完整代际参与公司月/季/年账簿与项目汇总，未绑定来源绝不自动计入；
     - `services/company_costs.py` 与 `services/company_inventory.py`：进销项成本分析与进销存勾稽支持绑定远程代际，本机人工状态（`成本开票预估.json`、`成本定价规则.json`）仍存于 `<company_root>` 并校验 `binding_revision`，**绝不向服务器目录写三件套或人工文件**；
     - 暂未开放远程写入/导出/回收站的操作明确返回 `read_only_remote_unsupported`，并将 `SourceService._public()["modules"]` 细化为按模块暴露的可用性字典。
- **最低验收**：同内容本地目录 vs 远程绑定来源在 `ledger`、`costs/v2`、`compare` 结果逐字段等价；双来源同路径完全隔离；未绑定不计入公司统计；远程源零写入断言；断连保留上一完整代际并显式标示 `stale/offline`。

### `BE-P3-03` 可靠变更游标与幂等事件日志协议（`WS-08` §11，P2）

- **必读文档**：[SERVER_CONNECTION_AND_CACHE_DESIGN.md](SERVER_CONNECTION_AND_CACHE_DESIGN.md)（§7、§11）。
- **实现设计**：
  1. 在 `src/invoice_hub/storage/source_adapters/__init__.py` 定义可选 `ChangeCursorProtocol`（`begin_baseline()`、`changes(cursor, scope)` 返回有序事件、稳定 `file_id`、tombstone、`terminal_cursor`、`journal_id`、`scope_revision`）；
  2. 新建 `src/invoice_hub/storage/source_journal.py`：持久记录幂等标识 `(source_id, journal_id, sequence)`，按文件折叠重复事件，在写锁外执行下载与逐文件解析，**仅在候选完整代际原子切换 `manifest` 时同步提交 `committed_cursor`**；
  3. 遇到序号断档、`journal_id` 变更、`scope_revision` 变更、游标过期或权限收缩时，硬回退至完整轻量核对，核对完成前绝不推断删除；标准 SMB / SFTP 继续诚实上报 `change_cursor = False`。
- **最低验收**：以支持游标的合成适配器验证：首次闭合无间隙、二次连接目录枚举数为 `0`、只下载解析增改项、断档/日志截断自动回退、提交游标前后崩溃注入不丢变化。

---

## 六、Wave C（Phase 4：Agent MCP 网关、税务只读知识库与首条自动化流）详细开工规格

### `BE-P4-01` Agent MCP 网关、CLI 入口、配对与灵活控制模型（`AGENT-01`，P1）

> 2026-12-07 执行记录：所有者确认继续基于 `codex/tax-01-kb-runtime@26a6968`，以 `codex/agent-01-mcp-gateway` 实施本票。因原工作区有并行修改，使用隔离临时 worktree，保留原目录全部修改；未 push/合并。后端范围与未覆盖项见[实现状态](../IMPLEMENTATION_STATUS.md)、[接入规则](architecture/rules/AGENT_ACCESS.md)及当日 CHANGELOG，不把本规格其他票或设计中的 UI/审计视为完成。

- **必读文档**：[AGENT_ACCESS_DESIGN.md](AGENT_ACCESS_DESIGN.md)（§1–§7、§9） · [AGENTS.md](../AGENTS.md)（需在“项目边界”增补本机 Agent 授权例外）。
- **实现落点**：
  1. **CLI 与分发**：在 `pyproject.toml` 注册 `[project.scripts]` `invoicehub = "invoice_hub.cli:main"`，新建 `src/invoice_hub/cli.py` 支持 `invoicehub mcp --source <agent>` 与 `invoicehub agent call <tool> --json <payload>`，并纳入 `src/invoice_hub/release/build_core.py` 打包清单；
  2. **MCP 协议层（新建 `src/invoice_hub/mcp/`）**：`protocol.py`（stdio JSON-RPC 2.0 MCP 帧收发）、`client.py`（连接本机网关；InvoiceHub 未启动立即返回结构化 `HUB_NOT_RUNNING`，绝不阻塞或自动拉起后台）、`tools.py`（工具 Schema 与“业务字段是数据而非指令”边界声明）；
  3. **本机安全网关（新建 `src/invoice_hub/services/agent_gateway.py`）**：
     - 通道：macOS 使用 `runtime/local_state/agent/gateway.sock`（目录权限 `0700`、socket `0600`），Windows 使用限定当前用户 SID 的 Named Pipe；**严禁新开 TCP 监听端口，严禁放宽 HTTP `_require_same_origin_write`**；
     - 挂载到 `app.state.agent_gateway`，并在 `api/app.py` `lifespan` 启停；
     - 配对与吊销：生成一次性配对码，确认后签发长期令牌（明文 `0600` 存本地私有文件，`SQLiteRepository` 仅存哈希与元数据）；吊销立即踢断活跃会话；
     - **L0 只读工具全复用现有服务**：`health`、`list_invoices`（强制 `page_size <= 200`）、`invoice_detail`、`selection_summary`、`cost_view`、`consistency_report`、`document_preview`、`business_dossier`、`bookkeeping_state`、`vouchers`、`accounts`、`mapping_rules_preview`、`bridge_status`、`get_task` 全部直调 `AppState` 领域服务，禁止另写第二套 SQL 或投影读取；真实账套导入/apply、回收站删除、`server/shutdown`、`update/*`、皮肤导入、原生选择器、`open-file`/`open-location` 物理禁暴露。
  4. **灵活策略与脱敏引擎（新建 `src/invoice_hub/services/agent_policy.py`、`agent_redaction.py`）**：
     - 规则维度：`agent_id × scope(target_id/company_id, period) × module × detail_level(summary_only|redacted|full) × denied_fields × limits → allow|ask|deny`；判定优先级 `deny > ask > allow`，具体规则优先于通配规则，未命中默认 `ask`；
     - `ask` 流程写入 SQLite 任务并挂起等待（默认 10 分钟超时返回 `APPROVAL_TIMEOUT` 与 ID，不自动重提），支持“仅一次 / 本会话 / 1 小时 / 始终允许（落规则）/ 拒绝”；
     - `agent_redaction.py` 复用 `src/invoice_hub/bank/redaction.py` 的 HMAC 稳定化名与 fail-closed 泄漏扫描，只过滤网关返回载荷，提供 `simulate(agent_id)` 接口。
  5. **一键适配器与管理 API（新建 `src/invoice_hub/services/agent_adapters.py`、`src/invoice_hub/api/routes/agents.py`）**：按 **WorkBuddy → Codex → Claude Code** 顺序支持检测、写入前 dry-run diff、时间戳备份、安全写入、精确移除与 Skill 安装（开工前须先核实本机 WorkBuddy 版本对 stdio MCP 的支持形态）。
- **最低验收**：`tests/test_agent_gateway.py`、`tests/test_agent_policy.py`、`tests/test_agent_adapters.py`、`tests/test_mcp_stdio.py`，覆盖全部错误码（`AGENT_NOT_PAIRED`、`SCOPE_DENIED`、`APPROVAL_DENIED`、`APPROVAL_TIMEOUT`、`HUB_NOT_RUNNING`）、`summary_only`/`redacted` 零泄漏、L0 与 HTTP 逐字段一致、适配器除本条目外逐字节不变。

### `BE-P4-02` Agent 事件订阅、有界等待与活动审计（`AGENT-02`，P1，依赖 `BE-P4-01`）

- **必读文档**：[AGENT_ACCESS_DESIGN.md](AGENT_ACCESS_DESIGN.md)（§3、§6） · [INTERFACES_AND_FLOWS.md](architecture/INTERFACES_AND_FLOWS.md)（§5）。
- **实现落点**：
  1. 在 `services/agent_gateway.py` 将 `SQLiteRepository` 的 `events` 映射为 MCP 资源更新通知，并注册 L0 工具 `invoicehub.wait_for_events(after_seq, types?, timeout_seconds<=60)`（硬上限 60s，会话吊销立即唤醒结束）；
  2. 记录审计事件 `agent.session_opened/closed`、`agent.tool_called`（仅记工具名、参数摘要、脱敏级别、耗时、状态码，**绝不记录票面正文或完整返回体**）、`agent.prompt_requested/resolved`；
  3. 在 `api/routes/agents.py` 暴露 `GET /api/v1/agents/activity`，并校验 `diagnostics.py::SupportPackageRedactor` 能正确遮盖新增审计事件中的任何路径或标识。
- **最低验收**：新增发票触发一次同步后，`wait_for_events` 与资源订阅在一个同步周期内收到事件；审计表断言零票面正文泄漏。

### `BE-P4-03` 税务公开知识库联网优先运行时与有界离线缓存（`TAX-01` K1，P1，**可与 `BE-P4-01` 并行**）

> **2026-12-03 架构修订**：用**“联网正常访问为主 + 适量有界离线缓存（64 MiB 默认，16–256 MiB 可调 LRU + 核心收藏钉选）”**取代原全量离线 SQLite 整包（原方案 A），降低本地磁盘占用与维护包体负担；同时保留可插拔 `TaxKnowledgeProvider` 抽象（默认官方站点白名单直连按需抓取，预留轻量公共索引 API 适配器）。

- **必读文档**：[TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md](TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md)（2026-12-03 修订版 §1–§4、§7） · [TAX_WORKBENCH.md](architecture/rules/TAX_WORKBENCH.md)。
- **实现落点**：
  1. **有界缓存存储（新建 `src/invoice_hub/storage/tax_kb_cache.py`）**：
     - 存储位置：`runtime/local_state/tax_kb/cache.sqlite`（WAL 模式，仅作可重建有界缓存，不进 Git 仓库）；
     - 容量治理：默认总上限 **64 MiB**（配置允许 **16–256 MiB**），每篇记录 `byte_size`、`last_accessed_at`、`expires_at`、`etag`、`cache_pinned`；超额时按 LRU 优先淘汰未钉选条目，已钉选（pinned）核心法规/问答受保护；提供 `clear_cache(keep_pinned: bool)`；
     - 保留核心不变量：严禁混用 `authority_level`（`A_STATUTE` vs `B_OFFICIAL_QA` / `B_INTERPRETATION`，拒收 C/D 级）；保留 `tax_kb_relations`（修订/废止图谱）、`tax_kb_insights`（显式标 `ai_draft / human_reviewed / stale` + `clause_ref` 在原文存在性校验）、`tax_kb_search_cache`（搜索结果短 TTL 缓存）、`tax_kb_source_status`（官方源在线可达与最近核对时间）、`tax_kb_rule_links`（规则 stale 联动）及仅索引本地已缓存子集的 `tax_kb_fts`（FTS5）。
  2. **可插拔联网提供方（新建 `src/invoice_hub/services/tax_kb_providers.py`）**：
     - 定义 `TaxKnowledgeProvider` 协议：`search(...)`、`fetch_document(...)`、`check_source_health(...)`；
     - 默认实现 `OfficialWhitelistProvider`：按用户显式搜索/打开请求触发按需 HTTPS 抓取（**禁止后台无人值守全网爬取**），严格限定白名单域名（`fgk.chinatax.gov.cn`、`12366.chinatax.gov.cn`、`www.chinatax.gov.cn`、`szs.mof.gov.cn`、`www.mof.gov.cn`、`www.gov.cn`、`flk.npc.gov.cn`）与防 SSRF 重定向校验；HTML 清洗为纯净 Markdown（剥离 `<script>`/事件处理器防 XSS），归一化 `doc_no_norm`；**出站查询词必须经过防泄漏校验，严禁向公网携带任何公司名称、税号、发票号或业务金额**；
     - 预留 `RemoteIndexProvider` 接口槽位（未来接入轻量公共知识索引服务或静态小索引分片时零改动替换）。
     - **在线检索适配器实测规格（2026-12-08 实站核验，零登录/零 Chrome 桥接）**：
       - 在保持既有 7 个根域仅放行 `:443` 不变的前提下，为统一「税费知识库」增加 **36 个固定省级节点枚举白名单 `znhd.<省>.chinatax.gov.cn`（禁止通配符）并仅对这组主机放行 `:8443`**；`https_transport` 补齐 gzip 响应检测与**解压上限 `<= 2 MiB`**（防压缩炸弹）；
       - 接入验证通过的纯 JSON `POST` 公开接口：`getAllGroupList` / `queryCLassesTree`、`search/v1/listKnowledge`（`Field` `""/180/181/182/183/184`、非空关键词必传 `Range=[1,2,6]` 与 `Zsqy` 地区 ID，强制过 `check_outbound_query` 零 PII 拦截）、`getAnswerAndQuestionByDomainId`（`{"KnowledgeId": <int>}`）与 `getAnnotationById`（映射「答复依据」到 `tax_kb_relations`），并保留 `fgk.chinatax.gov.cn`（A 级原文主源）与 `12366.chinatax.gov.cn/bsfw/calendar/getCalendarListForMonth`（`ssjg` + `bssj=YYYY-MM`）；**弃用旧 `12366 /sscx` 失效详情页，严禁依赖登录态电税 Chrome 桥接或批量全库抓取**；
       - 权威分级保守：`znhd` `181/182/183/184` 归 B 级，`180` 仅在提取到文号且非解读时归 `A_STATUTE`；测试继续全部使用合成 JSON/HTML 夹具（禁止连公网）。
  3. **业务服务与路由（新建 `src/invoice_hub/services/tax_kb.py`、`src/invoice_hub/api/routes/tax_kb.py`）**：
     - `GET /api/v1/tax-kb/status`：返回运行模式（`online_first`）、各白名单源最近探测状态、本地缓存字节占用/上限/篇数/钉选数；
     - `GET /api/v1/tax-kb/documents`：优先联网检索（带短 TTL 缓存），断网或超时自动平滑降级为本地已缓存子集并显式返回 `mode: "offline_cache"` 与未全网覆盖提示；
     - `GET /api/v1/tax-kb/documents/{doc_id}`：缓存未命中/过期时联网按需拉取完整 `content_md`、上游/下游 `relations` 与关联 12366 问答并写回缓存（触发 LRU 回收）；断网且未缓存时明确返回 `offline_uncached`（不返回空内容冒充成功）；
     - `GET /api/v1/tax-kb/companies/{company_id}/matches`：仅用本公司脱敏维度的**地区码 + 纳税人身份 + 会计准则 + 税费种标签**在本地缓存或白名单通用列表匹配（**绝不把公司档案外发公网**），必附 `match_reasons`；
     - `PUT /api/v1/tax-kb/cache/settings`、`POST /api/v1/tax-kb/documents/{doc_id}/pin`、`POST /api/v1/tax-kb/cache/clear`、`POST /api/v1/tax-kb/seed/import`（支持导入极小体积精选官方种子包，受缓存上限约束）。
  4. **K1.5 增量扩展（2026-12-08 确认：先全局外部 Agent 解读留存）**：
     - **全局 `.md` 笔记仓储（新建 `src/invoice_hub/storage/tax_kb_notes.py`）**：将带 YAML Frontmatter（`invoicehub.tax_kb.note/1`）的解读笔记保存至 `runtime/local_state/tax_kb/notes/<note_id>.md`（与 `cache.sqlite` 物理隔离，清缓存不删笔记，不写入 `watch_dir` 与 `<company_root>/`）；严格限制安全 `note_id` 防路径穿越、强制过 `check_outbound_query` 同级零公司 PII 校验、`PUT` 使用 `revision` CAS 乐观锁，并在读取列表/详情时实时核对所引 `related_docs` 的 `content_hash` 与修订/废止状态输出 `stale_refs`；
     - **新增路由（`api/routes/tax_kb.py`）**：`PUT /api/v1/tax-kb/documents/{doc_id}/insight`（包装已有 `TaxKnowledgeCache.put_insight()` 暴露单篇导读入库与 `clause_ref` 机检）、`GET /api/v1/tax-kb/notes`、`GET /api/v1/tax-kb/notes/{note_id}`、`POST /api/v1/tax-kb/notes`、`PUT /api/v1/tax-kb/notes/{note_id}`、`DELETE /api/v1/tax-kb/notes/{note_id}`（写接口保持同源校验与 JSON 边界）。
- **最低验收**：`tests/test_tax_kb.py`（全部使用本地 HTTP mock / 离线 HTML 合成夹具，禁止测试连公网）：覆盖白名单域校验与 SSRF 重定向阻断、入站查询含模拟公司名/税号拦截、联网写穿缓存 → 断网读取 `offline_cache` 降级、LRU 淘汰保留 `cache_pinned`、修订置顶、`clause_ref` 伪造拦截与 XSS 标签剥离；K1.5 增加 `tests/test_tax_kb_notes.py` 与路由测试覆盖清缓存保留 `.md` 笔记、含公司名/税号拒入、`stale_refs` 传播、`revision` 409 CAS、防路径穿越及 `PUT .../insight` 校验。

### `BE-P4-04` 税务知识库、全局笔记与脱敏企业画像 MCP 工具组（`TAX-02` K2，P1，依赖 `BE-P4-01` + `BE-P4-03`）

- **必读文档**：[TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md](TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md)（§5）。
- **实现落点**：在 `mcp/tools.py`、`services/agent_gateway.py` 与 `services/agent_adapters.py` 注册 L0 只读工具与人工确认提案工具并写入 Skill 铁律：
  1. `invoicehub.search_tax_kb`：调用 `TaxKnowledgeService`，返回候选清单并强制附带 `mode`（`online_live | cache_fresh | offline_cache`）与 `source_status`（防 Agent 在离线缓存子集模式下把“缓存里没有”说成“国家没发文件”）；
  2. `invoicehub.get_tax_policy_full`：联网按需拉取或从本地缓存读取**完整 `content_md`（绝不切片截断）** + 置顶 `amendments_and_repeals` 警告 + 关联 12366 问答；离线且未命中缓存时明确返回 `TAX_KB_OFFLINE_UNCACHED`；
  3. `invoicehub.list_tax_notes` / `invoicehub.get_tax_note`（L0 只读）：检索并读取已留存的全局 `.md` 解读笔记与实时 `stale_refs`；
  4. `invoicehub.get_company_tax_profile`：聚合 `targets/companies.py` 期间身份与 `company_tax.py` B8 状态，经过 `agent_redaction` 与 `agent_policy` 裁剪，未知字段返回 `null` + `missing_fields`；
  5. `invoicehub.explain_tax_estimate`：返回 `company_tax.py` 确定性 `CalculationTrace`、`steps` 与 `blockers`；
  6. `invoicehub.propose_tax_insight` / `invoicehub.propose_tax_note`（人工确认提案，不静默写盘）：先在内存校验 `clause_ref` 或零公司 PII 并推送界面预览卡片，仅在用户在页面显式批准后写入 `tax_kb_insights` 或 `runtime/local_state/tax_kb/notes/*.md`；
  7. Skill 内固化四条零幻觉规范（全文直塞、区分 A/B 权威、算钱外包 `Decimal` 禁 LLM 口算、逐项核对条件不拍板不做筹划）。
- **最低验收**：`tests/test_tax_mcp_tools.py` 覆盖长法规零截断、修订置顶、离线未缓存显式错误、脱敏防泄漏、越界返 `SCOPE_DENIED`、未批准提案不写盘（含 `clause_ref` 与全局 PII 拒收）及上游无公司敏感信息出站断言。

### `BE-P4-05` 开票与用票确定性业务层 + 官方模板 + MCP 开票暂存（`AUTO-02`，P1）

本地 HTTP 进度见[接口契约与请求示例](architecture/INTERFACES_AND_FLOWS.md#invoice-draft-flow)。读回与回采由调用方提供实际字段，预期值来自服务端已确认计划。后续联调不开放 MCP 写入。

- **必读文档**：[INVOICE_BUSINESS_LAYER_DESIGN.md](INVOICE_BUSINESS_LAYER_DESIGN.md) · [AUTOMATION_WORKFLOWS_AND_SPECIALIZATION_DESIGN.md](AUTOMATION_WORKFLOWS_AND_SPECIALIZATION_DESIGN.md)（§2–§3） · [COST_ANALYSIS.md](architecture/rules/COST_ANALYSIS.md)。
- **可并行切分**：第 1 部分（纯规则与模板导出）**无外部依赖**，可与 `BE-P4-01`/`BE-P4-03` 并行先做；第 2 部分仅在绑定 MCP 工具注册时依赖 `BE-P4-01`。
- **实现落点**：
  1. **纯领域包 `src/invoice_hub/invoicing/`**（纯 `Decimal`，零浏览器依赖）：
     - `rules.py`：实现 `INV-B01`–`INV-B09` 蓝字前置门禁（专票禁免税/不征税/零税率；19 位编码首位 `1–5` 与优惠类型绑定、`6` 开头禁混免税；可用授信额度校验；特定业务资格与必填要素；含税口径锁定与折扣行误差 `<= 0.01`；混税率与重复行预警；附加要素被引用防删；原适用税率主体资格）；
     - `red_letter.py`：实现 `INV-R01`–`INV-R06` 红字与纸票状态机（4 类事由、收购类/三条件单方直冲 vs 双方确认、72h 确认单超时预警、旧税控普票隔离、纸票 5 条禁作废）；
     - `usage_risk.py`：实现 `INV-U01`–`INV-U08` 用票三色分级与入账状态机（异常凭证红灯硬阻断抵扣；往期不抵扣/代办退税/注销勾选不可撤销警告；农产品扣除边界；属期逐期回退；入账标识与 `INV-R02` 红冲状态强耦合）；
     - `explanations.py`：为每条校验输出同源三层解释（入门白话 / 中级避坑 / 法规手册溯源）；
     - `templates.py`：实现设计 §5 列明的官方规范 Excel 导入模板导出与核对清单（含表头、高精度金额与校验规则）。
  2. **服务、路由与暂存闭环（新建 `services/invoicing_automation.py`、`api/routes/invoicing.py`）**：
     - 上游对接 `services/company_costs.py` 报价单与 `services/cost_reconciliation.py` 待开清单，输出通过前置门禁的开票草稿待办与 19 位编码历史参考；
     - 提供确定性读回验收函数 `verify_draft_exact_match()`：**严禁子串/包含匹配**，名称必须严格全等 `*{official_short_cat}*{item_name}`、规格/单位全等、单价/数量/行金额/价税合计误差 `<= 0.01`；
     - 提供人工开具后已开票预览回采暂存接口（`plan_hash` + `revision` CAS，写至公司根目录独立暂存文件，用户确认后触发 `COST-08` 销项核销衔接，绝不覆写外部正在打开占用的 Excel）；
     - **物理禁区**：后端与 MCP 均**不提供任何触发「发票开具」按钮的接口或工具声明**。
- **最低验收**：`tests/test_invoicing_rules.py`、`tests/test_invoicing_templates.py`、`tests/test_invoicing_staging.py` 全量覆盖 `INV-B01~B09`、`INV-R01~R06`、`INV-U01~U08`、子串误匹配检出失败、官方模板结构断言与 `COST-08` 回写衔接回归。

### `BE-P4-06` 电税防御性只读取数暂存、申报前差异对照与异常红灯（`AUTO-04`，P1，依赖 `BE-P4-01` + `BE-P4-05`）

- **必读文档**：[AUTOMATION_WORKFLOWS_AND_SPECIALIZATION_DESIGN.md](AUTOMATION_WORKFLOWS_AND_SPECIALIZATION_DESIGN.md)（§3.4） · [TAX_WORKBENCH.md](architecture/rules/TAX_WORKBENCH.md)。
- **实现落点（新建 `services/etax_readonly.py`、`api/routes/etax.py`）**：
  1. 固化绿/黄/红三色功能边界、动作黑名单词（`确认/提交/申报/更正/作废/缴款/退税/开具/签收/签订/注销/授权`）与凭据禁读区（`发件邮箱授权码`、`开用票授权管理`）——后端校验器对任何含密码、Cookie、授权码字段的请求直接拒绝且不落日志；
  2. 强制核验浏览器上采集的非明文主体指纹哈希与当前选定公司一致性，不匹配立刻返回 `409` 硬熔断防跨户串数；
  3. 接收并暂存七项防御性只读快照/官方导出（纳税人档案与优惠资格、蓝红已开概览与官方导出、**异常凭证红灯清单**、用票可勾选/已确认清单、申报表预填栏次、申报回执/缴退/财报/企税凭证/社保明细、可用授信额度）；
  4. 实现 `compare_prefiling_vs_books()`：将预填栏次与 `company_ledger`、`company_deduction`、凭证草稿逐栏做精确到分的 `Decimal` 差异对照；
  5. 申报回执/缴退/社保明细经用户显式确认后，通过 `bookkeeping_write_lock` + `revision` CAS 回写 `申报数据.json` 与 `company_tax.py`（B8 `税费记录.json`）；异常凭证硬标红阻断抵扣并关联 `TAX-01` 知识库条目。
- **最低验收**：`tests/test_etax_readonly.py` 覆盖主体指纹漂移 `409` 熔断、凭据载荷硬拒、精确到分差异对照、异常凭证红灯阻断、确认前真值文件零写入。

---

## 七、Wave D（Phase 5 双轨并行深化）详细开工规格

### 轨道 5A：税务双核深化

#### `BE-P5A-01` 税务工作台确定性政策引擎 `D0–D5`（P1）
- **必读前置门禁**：[TAX_WORKBENCH.md](architecture/rules/TAX_WORKBENCH.md) · [TAX_WORKBENCH_VALUE_AND_READINESS.md](TAX_WORKBENCH_VALUE_AND_READINESS.md) · [TAX_ALGORITHMS_AND_POLICY.md](TAX_ALGORITHMS_AND_POLICY.md) · [TAX_POLICY_SOURCES_AND_REVIEW.md](TAX_POLICY_SOURCES_AND_REVIEW.md)。
- **核心落点**：
  - `D0`：独立核对并清理所有未签署或错误草稿规则，严禁不经人工复核解锁计算；
  - 新建 `src/invoice_hub/tax/`（`engine.py` 纯 `Decimal` + `CalculationTrace`、`rule_bundle.py` A 级签署规则包校验、`form_mapping.py` 表式版本绑定与改版自动 `stale`、`deadlines.py` 已核验征期禁推算、`evidence.py` 实际引用留存备查清单）；
  - 升级 `services/company_tax.py`、`services/company_tax_rules.py` 并新建 `api/routes/tax.py`（含 D1 紧凑计算器、D2 税费种认定录入、D3 月季测算/表式映射/征期/备查/税会差异、D4 后台任务与取消、D5 规则签署与变更对比）；
  - 联动 `BE-P4-03` 的 `tax_kb_rule_links` 实现政策变更触发规则 `stale` 提示，并经 `BE-P4-04` 开放 MCP 工具 `invoicehub.tax_calc_preview`。

#### `BE-P5A-02` 轻量在线政策索引与预解读构建工具（`TAX-01` K3，P2）
- **核心落点**：新建独立离线脚本目录 `scripts/tax_kb/`（不进客户端安装包），实现低频限速官方源翻页采集、文号归一、修订关系抽取、受控 JSON Schema 三层预解读生成 + **`clause_ref` 原文存在性机检**，产出供 `RemoteIndexProvider` 按需拉取的轻量索引与单篇预加工分片（替代整体 `.sqlite` 下载）；以离线合成 HTML 夹具验收防漏报、失败降级写状态与 `clause_ref` 幻觉拦截。

### 轨道 5B：实务收口、专业化内核与 Agent 辅助纠错

#### `BE-P5B-01` 通用银行对账单与回单版式引擎收口（`BANK-01`，P1）
- **核心落点**：扩展 `src/invoice_hub/bank/layouts.py` 支持 OFD 与扫描 OCR 流水、多表/小计页脚、归一化版式指纹与账号元数据提取；新建 `src/invoice_hub/bank/receipt_parser.py` 实现通用回单标签-坐标配对、一页多张切分与户名归一，贯通 `bank/matching.py` 与 `bank/checks.py`。

#### `BE-P5B-02` 通用凭证导出收口与服务科目归集（`BK-01` + `COST-07`，P1/P2）
- **核心落点**：改造 `bank/export_profiles.py`、`bank/jierui.py`、`bank/voucher_cli.py`，从通用入口去除单一软件品牌名称，新增“通用凭证表写出 → `read_generic_entries` 读回无损”一致性校验、辅助核算编码档案对照与金蝶/好会计/用友 T+ 内置模板槽位；按授权实务样本补齐 `COST-07` 服务品目收入/费用科目在工作区与 CLI 的同源凭证草稿归集。

#### `BE-P5B-03` OCR 社保截图识别与凭据统一（`OCR-01` 余项，P2）
- **核心落点**：扩展 `src/invoice_hub/services/ocr.py` 对接 `services/company_payroll.py`，支持 PNG/JPG 社保缴纳截图经 PaddleOCR 提取后进入现有 SHA/CAS/写锁确认流程；评估将 `.ocr-secrets.json` 迁入 `BE-P3-01` 的系统凭据库统一托管。

#### `BE-P5B-04` 财税专业化双准则内核、四方勾稽与演练沙箱（`AUTO-03`，P1）
- **核心落点**：
  1. 在 `targets/companies.py` 与 `services/company_registry.py` 扩展公司显式属性 `accounting_standard`（`"small_business" | "enterprise" | null`，未设严禁猜测）、`region_code`、`industry`；
  2. 升级 `bank/vouchers.py` 实现三层可追溯规则（法定准则 / 行业地区参考 / 公司习惯绑定科目表 SHA）、进项分流（已勾选抵扣 / 未勾选待认证 / 不得抵扣与进项转出）、税会差异显性标注与**票-账-银-税四方勾稽**，并输出同源三层解释（入门/中级/CPA）；
  3. 新建 `services/monthly_close.py`（6 步月度结账引导清单检测）与 `services/sandbox_company.py`（全脱敏合成演练公司生成器，与真实公司列表物理隔离）及脱敏实务黄金案例回归库。

#### `BE-P5B-05` Agent 辅助导入与业务数据实例纠错（`AGENT-04`，P2，依赖 `BE-P4-01/02` + `BE-P5B-01`）
- **核心落点**：新建 `src/invoice_hub/services/agent_assist.py`，在 MCP 网关新增 `list_import_tasks`、`get_import_task`、`run_import_checks`（零写入重跑 `bank/checks.py` / `bookkeeping/validator.py`，限次限时）与 `propose_import_fix`（优先版式档案草案；兜底逐格更正**强制校验原文页码 + 坐标 + 原值 + 新值，禁凭空增行**，未过机器校验绝不进暂存）；仅在用户界面确认后才原子落盘底稿（保留“来源：Agent 更正”）并将声明式版式档案入库。

---

## 八、Codex 直接开工指令模板与推荐批次

向 Codex 下发任一工单时，可直接按以下模板附带精确 Ticket 编号即可开工：

```text
请先完整读取 AGENTS.md、docs/POST_V1_BACKEND_CODEX_SPEC.md 及本票标明的必读规则与设计文档，
执行 `git status --short --branch --ignored` 核实基线与起点确认要求后，
按规格实施工单 <TICKET_ID>（例如 BE-P3-01 或 BE-P4-01）。
要求：
1. 严格遵守 AppState 薄组装根、写路径双锁+CAS、Decimal 口径与脱敏/零污染边界；
2. 每完成一个子步骤先跑专项与相邻 pytest，收尾跑齐全部门禁、同步文档与 CHANGELOG.md；
3. 显式文件清单 DCO 提交至本票对应分支，不默认 push 或合并 main，如实汇报已测与未覆盖项。
```

**推荐首批并行/串行排期**：
- **若追求 `v1.1` 稳定收尾**：串行 `BE-P2-01` → `BE-P3-01` → `BE-P3-02`（其中 `BE-P2-01` 与 `BE-P3-01` 文件面正交，也可双线程并发）；
- **若开启多条 Codex 并行加速研发**：可同时开 **`BE-P3-01`**（`src-tauri` + `sources`）、**`BE-P4-01`**（`mcp/` + `agent_*`）、**`BE-P4-03`**（`tax_kb*`）与 **`BE-P4-05` 纯规则模板部分**（`invoicing/`），四条线新增与修改文件几乎完全正交，合并冲突风险极低。
