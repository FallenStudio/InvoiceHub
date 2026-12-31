# 更新体系开发说明

## 当前状态

[v1.2.0](https://github.com/FallenStudio/InvoiceHub/releases/tag/v1.2.0) 已于 2026-12-31 公开。GitHub Pages 同步提供[双端手工下载信息](https://fallenstudio.github.io/InvoiceHub/updates/stable/manual.json)与 [Windows 兼容信息](https://fallenstudio.github.io/InvoiceHub/updates/stable/latest.json)。两端都关闭自动安装。v1.0.0 用户请手工下载。详见[验收记录](RELEASE_READINESS.md)。

`v0.3` 才引入公开更新体系：安装包只放 GitHub Releases，同仓库 GitHub Pages 提供 Feed。L10-D 已在源码与 contracts 中把 authenticated startup restore、完整 host-owned candidate、response-before-private-commit、Tauri 内置下载/签名验证、monitor recovery 和双平台 relaunch 接入 Host runtime。L9 构建并隔离烟测的 ordinary schema-3 macOS arm64 development `.app` 与当前 internal-alpha profile 都明确禁用 updater delegation。L10-E 另增加精确、不可安装的 development recovery-smoke profile：它只有固定不可达 loopback endpoint 和无验签能力 key sentinel，用于运行 startup restore，不是 Feed 或发行 profile；macOS arm64 隔离样本已恢复并停止 owned monitor、删除 marker并完成进程/端口/临时目录清理，未发起 update request。不得把源码接线、development smoke 或 Swift/Sparkle 参考代码描述为已完成的发行更新器。

## 无签名双平台手工下载更新（双文件兼容策略）

在暂未启用 Apple Developer ID / Sparkle 签名与 Windows Authenticode 签名阶段，公开版本采用**无签名双平台手工下载**模式（`updater.enabled` 继续保持 `false`，绝不静默下载或自动安装，也严禁伪造 `macos-arm64-sparkle` 签名项）：

- **双文件锁步兼容**：
  - `UPDATE_FEED_URL`（新版客户端主更新源）：`https://fallenstudio.github.io/InvoiceHub/updates/stable/manual.json`，使用 `scope: "dual-platform-manual"`，同时提供 Windows（`windows-x86_64-portable`，可选 `windows-x86_64-nsis`）与 macOS（`macos-arm64-preview-dmg` 或 `macos-arm64-dmg`）真实产物元数据、体积、SHA-256、收据与同源 `source_commit`/`core_build_id` 校验；`macos-arm64-sparkle` 在该 scope 中被显式禁止。
  - `LEGACY_UPDATE_FEED_URL`（旧 `v1.0.0` 兼容源）：`https://fallenstudio.github.io/InvoiceHub/updates/stable/latest.json`，继续保持 `scope: "windows-only"`，兼容旧版 Windows 元数据格式，macOS 对此格式返回 `unsupported`。已发布的 `v1.0.0` 固定使用旧域名，允许列表未包含新站。新站发布此文件无法保证旧客户端收到通知，请从 GitHub Releases 手工下载。
  - 统一生成与校验入口：`python -m invoice_hub.release.manual_update_metadata generate` 先逐项核验 Windows/macOS 构建收据（强制要求 `verification.complete=true`，阻断未终验收据）与实际文件字节，再同时写出锁步的 `manual.json` 与 `latest.json` 并执行 `validate_manual_and_legacy_parity()`；`verify` 子命令复核单文件或双文件一致性。
- **包类型映射与防降级边界**：
  - `windows/x86_64/portable` 匹配 `windows-x86_64-portable`；`windows/x86_64/nsis` 优先匹配 `windows-x86_64-nsis`，缺省时回退 `windows-x86_64-portable`。
  - `macos/arm64/preview-dmg` 优先匹配 `macos-arm64-preview-dmg`，并兼容未来正式 `macos-arm64-dmg`；正式签名目标 `macos/arm64/dmg` / `sparkle` 绝不降级匹配无签名的 `preview-dmg`。
- **客户端下载交互与 Pages 部署门禁**：
  - `AboutService` 在状态中附加 `can_direct_download` 与 `can_auto_install` 两个只读布尔能力标记（不读取或暴露进程内 host approval）；当未启用宿主自动安装时，Vue 与经典设置页均隐藏「安装更新」按钮，避免点击误报 503。
  - 发现新版本后，点击「直接下载安装包」调用 `POST /api/v1/about/links/download`，服务端二次校验当前缓存 `artifact.url` 位于 HTTPS 白名单且严格匹配本仓库 `/releases/download/<tag>/<filename>`（无路径穿越/查询串）后交由系统默认浏览器下载；「查看发布页」继续经 `POST /api/v1/about/links/releases` 打开对应 Tag 发行页，并保留 SHA-256 复制与手工替换提示。
  - `.github/workflows/pages.yml` 调用 `scripts/dev/stage_pages_site.py --require-paired-feeds`，仅复制 `website.py` 白名单官网资源；当 `updates/<channel>/` 存在更新源（或出现 `manual.json`）时，强制要求 `manual.json` 与 `latest.json` 成对存在并通过 schema 与 parity 校验门禁后才部署 GitHub Pages。

## 固定边界

- `GET /api/v1/about` 只读本地身份，不联网。
- 只有用户触发的 `POST /api/v1/update/check` 或显式启用的延迟检查可以访问固定 HTTPS Feed。
- Feed URL 和允许主机不能由用户配置覆盖。检查必须限制 DNS、连接、重定向、头、正文和总时限，并保留最后一次有效缓存。
- Host RPC token 只由 host 传给其直接启动的 Python backend；backend 启动时捕获 token 并从 descendant 环境清除，token 绝不进入网页、Tauri command/event、API 响应或日志。
- Monitor recovery 复用 backend-private 32-byte ownership secret，但 secret 不发送到固定端口。每个固定 request 与精确 response 都绑定 fresh challenge、method/path、空 body hash 或 status/body hash 的 HMAC-SHA256 transcript；Python 拒绝 incomplete/tampered/non-empty/transfer-encoded/replayed 认证请求，Rust 要求唯一 response proof 并常量时间校验。普通页面 bridge 请求保持原有未认证 localhost 语义，不能借此获得 updater authority。
- Ordinary development `stage/build` 与 internal-alpha 固定 `updater.enabled=false`。L10-E development 只有当 updater 对象恰好包含 `enabled/endpoint/public_key`，且后两者分别等于固定 `https://127.0.0.1:1/invoicehub-recovery-smoke/latest.json` 和解码为 `NOT A SIGNING KEY` 的 sentinel 时才可激活；任意 Feed/key/额外字段都拒绝。development Tauri overlay 的空 `pubkey` 只避免插件把缺省节点解析成 `null`，不含 endpoint 或验证权限；实际 sentinel 仍由编译哈希绑定的 host manifest 提供并经 Rust 精确校验。隔离 runner 预写 `auto_check_updates=false`，请求 allowlist 只有 health/status/stop，绝不调用 `update_check/update_install`，所以不能形成 candidate、验签或安装证据。
- `AppState` 在同一进程同时具备 Tauri host marker 和已配置 private Host RPC 时，把 API、设置页和后台 timer 对 `check_for_updates` 的调用都当作 delegated-install preflight：以非阻塞 `_host_update_lock` 串行化 allowlisted Feed metadata gate、host `update_check` 和安装。只有非 Tauri/非 host 进程的公开 `/api/v1/update/check` 保留 `UpdateService.check` 的 cache/ETag/busy 语义。host 检查锁竞争时必须立即返回不持久化 busy 结果，不访问 Feed/host candidate，也不得清除现有 approval；install 锁竞争则必须立即以脱敏 `HostRpcError` 失败，不消费 approval 或发送第二次 private RPC。取得锁后，Tauri host approval 必须在同一 session 取得并重新验证一个显式携带 `Cache-Control: no-cache`、不带 `If-None-Match` 的新 `200` Feed body；持久化缓存、ETag、`304`、离线或错误结果均不得授予 approval。只有该新 Feed 的 `latest_version` 与 host candidate version 完全一致，才授予进程内、一次性的 approval。Tauri updater builder 的 metadata 请求固定 5 秒总时限，不得使用插件/reqwest 默认的无时限请求占住 operation mutex 和 Host RPC 连接槽。
- 竞争的 hosted check 必须在构造 busy 响应后直接返回，不得再调用 `append_event` 或触发 SQLite 事件写入；成功与非竞争检查仍保留既有 `updates.checked` 事件语义。
- `POST /api/v1/update/install` 只接受 `{}`，不接收版本、URL、路径、签名或 artifact ID；host 候选最多保留 300 秒，由有界 listener loop 主动清除。Enabled runtime 只在 startup gate 释放和 `BackendHost` manage 后打开严格 `runtime_dir` marker store并先恢复；失败保留 marker、backend/WebUI 与诊断，同时阻断本进程 updater。Install 原子消费 fresh 完整候选、reserve runtime 并启动 execute/cancel latch worker；精确 `{"ok":true}` 完整写入并 flush 后，才执行 Tauri `download` 内置验签 -> owned monitor pause/recheck -> `install` -> platform relaunch。writer/spawn/latch loss 固定进入 `CommitLost` 且不得产生下载、marker、monitor 或安装副作用；事务失败尝试恢复并保留未闭合 marker。
- Windows updater `on_before_exit` 必须先调用 managed backend 的 keep-monitor shutdown/terminate 并确认退出；失败以非零状态阻止 installer launch。macOS 安装返回后必须先终止 backend、标记 relaunch prepared，再 `request_restart()`；普通 Quit 在 commit reserved/executing 时被阻止，prepared restart 才可跳过重复 shutdown。
- Host RPC 失败对 Web API 统一为不含 token、候选、URL 或 secret 的 `503 Update installation unavailable`。

## 发布元数据门槛

`latest.json` 和平台元数据必须由同一工具从实际资产生成。每次发布都校验版本、URL、长度、SHA-256、签名、source tag、package ID、core build、源码归档、SBOM 和收据的一致性。

公开 Feed finalizer 必须从实际安装器、签名证据、收据和由固定 release Tag 导出的源码归档重新计算身份。任一平台资产、Tag、源码归档、收据、版本、source commit、core build、package ID、长度、SHA 或签名发生冲突时，阻断 Feed。

## 验证范围

2026-08-16 的 L6-R 最小证据包含受控 Rust 1.85 离线 lifecycle contract（13 个 library、5 个 integration test），以及使用项目精确 runtime pins、`pytest==9.1.1`、`httpx2==2.9.1` 的隔离 Python 选择（31 个 tests，`DeprecationWarning` 视为错误）。后者证明的是进程内 API runtime/contract，不是 product FastAPI service 或 updater 运行。2026-08-17 的 L9/P1-Q 另证明 ordinary development host 能在隔离 state root 启动 owned backend、加载页面，并由真实 Cmd-Q 进入 structured keep-monitor shutdown；shutdown POST、stopped state 与进程/PID/端口清理通过，SSE 连接由显式 kill+wait 兜底。外部 AppleScript quit 仍可能绕过该路径。2026-08-24 的 L10-D 增加 authenticated recovery、startup restore、deferred commit、coordinator 与平台退出的源码/contract 证据；L10-E 再以锁定工具链离线构建专用 recovery App，并在临时 HOME/state/watch 中验证 owned monitor `running && ready`、marker 删除、显式 stop 与完整清理，runner 报告 `update_requests=0`。这些样本都不能成为真实 Feed、候选、下载验签、安装、重启或发行证据。精确命令、通过数量和未覆盖边界见 [Tauri 2 执行计划](TAURI2_EXECUTION_PLAN.md)。

每个平台最终 RC 只执行一次真实更新烟测，覆盖合法更新、篡改签名、用户取消、monitor 停止失败和成功重启。此前先运行命中 API、前端、Rust 和元数据代码的聚焦测试；完整回归每个 RC 最多一次。
