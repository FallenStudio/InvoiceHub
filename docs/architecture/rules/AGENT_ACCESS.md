# 本机 Agent 接入规则

## 2026-12-19 网银文字 PDF 与回单字段核对

bank 模块只有 `invoicehub.bank_layout_preview`。必须指定含活动目录的公司、活动目标及公司银行版式页面签发的临时 file_ref，不接受路径、交易值、固定账号或写入动作。拒绝仅摘要模式及期间参数。脱敏只返回列特征和机器字段，完整模式也不返回原始交易。通过校验的映射仅可暂存于进程内预览缓存，试算计划不得保存，页面带入后重新解析并由用户明确确认。

适用：BE-P4-01 / AGENT-01 的 MCP、CLI、配对、策略、脱敏与适配器。先完整读取 [AGENTS.md](../../../AGENTS.md)、[设计 §1–7、§9](../../AGENT_ACCESS_DESIGN.md)与[任务行](../AGENT_TASK_MAP.md#task-agent-access)。BE-P4-02 已接入事件订阅与活动审计。L1/L2 写工具继续暂缓。

## 通道与业务边界

- `AgentGateway` 挂在 `app.state.agent_gateway`，由 FastAPI lifespan 启停；管理路由独立于业务 HTTP 路由，不给 `AppState` 加门面。MCP 和单次 CLI 共用本机通道、身份、策略与领域服务。
- macOS/Unix 使用 `runtime/local_state/agent/gateway.sock`，目录 `0700`、socket `0600`，双方校验 peer UID。Windows 使用当前用户 SID 的 protected DACL Named Pipe，拒绝远程客户端并校验双方进程 SID。禁止 TCP 降级，也不放宽 `_require_same_origin_write`。
- 启动只清理同属当前用户、私有权限、连接明确被拒且 inode 未变的 stale socket；活动或结果不明确的端点保留并拒绝第二实例。取得端点后，遗留 pending 授权标 `approval_interrupted`，不自动恢复调用或重提。
- 基础业务工具目录封闭为 15 个 L0（与税务工具、事件等待和预制任务分组独立）：health、list_invoices、invoice_detail、selection_summary、cost_view、consistency_report、document_preview、business_dossier、bookkeeping_state、vouchers、accounts、mapping_rules_preview、bank_layout_preview、bridge_status、get_task。禁止动态方法、SQL、路径执行及原生打开、选择器、回收站、shutdown、update、真实账套 apply。
- MCP 只读 `prompts`（`prompts/list` / `prompts/get`）在 `mcp/prompts.py` 封闭维护 5 个静态财税提示词；参数强制 ASCII 地区码/年月、单行禁控制字符与长度上限，非法输入返 JSON-RPC `-32602`，仅返回 `role: "user"` 数据边界消息，不读私有业务文件、不联网、不绕过后续任何 `tools/call` 授权与脱敏检查。
- MCP `initialize` 在协商为 `2025-11-25`（SEP-973）时，于 `serverInfo` 返回 `title` 与内联 64×64 PNG + 矢量 SVG 的官方 `hi.` `icons`（零外网与路径暴露）；旧协议版本省略 `icons` 以兼容严格旧客户端。
- [四项预制任务](../../AGENT_ACCESS_DESIGN.md#presets)仅为既有 L0 的摘要别名。网关从已认证配对注入目标，禁止模型传目标、公司或级别。沿用底层模块的授权、额度、审批与返回限制。回执不授予权限，不能由 HTTP 或客户端提供结果。只审计工具、参数字段名与执行元数据，禁止记录回执值。
- 基础业务工具与 `wait_for_events` 每次调用必须携带当前 `target_id`；9 项税务工具（`tax_kb`/`tax` 模块，复用 `TaxArguments`）允许省略 `target_id`，由已认证网关绑定配对记录中的 `agent["target_id"]`（显式传入非配对值或活动目录切换后仍返回 `SCOPE_DENIED`，不随活动目录漂移）。公司只能指向包含活动目录的已登记公司。基础查询中仅发票列表接受 `period` 并按月过滤（`bank_layout_preview` 拒绝 `period` 与 `summary_only`）。税务组 `search_tax_kb` 传 `category`（`180`–`184`）须搭配 `source_id="chinatax_znhd"`，`get_company_tax_profile` 可选月份，`explain_tax_estimate` 必填月份，`get_tax_calendar` 必填 `month` 并拒绝通用 `period` 冲突。预制任务仅发票汇总可选月份。其余工具拒绝非空期间，防止误返全年数据。任务读取要求任务具有相同 `target_id`，授权任务还须属于当前 Agent。
- 金额、数量、税率直接复用既有领域服务的 Decimal 结果，不另写公式或第二套投影读取；未知继续为空。只读允许既有服务更新可重建读取缓存，不允许改变业务文件。

## 配对、规则与返回数据

税务工具仅在公开法规与 `get_tax_calendar` 公开日历返回分组保留原文、来源与机关字段（`authority_name` 豁免仅限日历工具；`document.attachments[].name` 与 `size_bytes` 豁免仅限 `get_tax_policy_full` 的公开法规附件），私有笔记、导读、顶层 `document.name` 与公司自由文本继续脱敏。先执行字段禁用。提案按配对来源记名，仅所属 Agent 可查任务。临时访问判定只绑定该次提案，批准前重验规则判定与版本，不能替代保存批准。升级随适配器分发的官方 `SKILL.md` 时须保留历史官方版本兼容校验，确保未改动旧版可平滑 `refresh`/`remove` 且用户自改文件一律返回 `409 ADAPTER_ENTRY_CONFLICT`。

- 配对先零写 preview，再生成 5 分钟有效的一次性确认码；确认在领域 RLock → `bookkeeping_write_lock` 下复核 revision / preview hash / 无链接路径后提交。长期令牌与 HMAC 密钥只进私有文件；SQLite 只存令牌哈希及元数据。规则、吊销也使用同一双锁与 CAS；损坏设置或凭据保留原状并拒写。
- 默认无规则为 ask；先取最具体规则，同等具体程度按 deny > ask > allow，字段关闭取并集、限额取最小值。明细粒度为 summary_only / redacted / full，不能用较低粒度的 allow 读取更高粒度。
- ask 任务只保存工具名与范围，默认等待 10 分钟，支持 once / session / hour / always / deny；hour / always 落设置，session 仅当前会话有效。超时携带 request_id，查询既有回执，不自动重提。吊销使活跃会话失效并关闭通道。 税务提案另用 `agent_tax_proposal`：只接受 approve/deny，预览正文由服务端闭包绑定；批准前不写笔记/洞察，批准时复核策略 revision 与 TargetProfile，笔记再校验 PII、法规快照与 CAS。批准先持久化 `proposal_approving`，税务页未知响应查询同一回执、不重发；过期提案在审批列表读取或新提案入队时终结为 `proposal_timeout` 并释放名额；重启时 pending 任务标记 `approval_interrupted`；approving 任务先按 request ID 查目标存储收据，有则恢复为 `proposal_saved`，无则标记 `approval_interrupted`，绝不自动重放。笔记将收据与正文原子替换，导读卡将收据与数据放入同一 SQLite 事务。
- 服务调用前后校验活动 target、身份与策略 revision；等待期间新增 deny 仍阻断，读取期间策略变化按 `STALE_REVISION` 拒绝返回。
- 返回载荷单独过滤，不改业务投影。HMAC 复用 `bank.RedactedView`；仅白名单数值/日期/机器 ID 保持字面值，未知自由文本丢弃、动态键化名，扫描命中敏感值则 `REDACTION_BLOCKED`。summary_only 只含结构合计，不含明细数组。full 仍遵守 denied_fields。
- 单页 ≤200、规则 max_rows ≤200、每日调用计数持久化；最多 16 个通道/会话/待审批，内部单帧 ≤2 MiB。路径代号仅在当前会话内反解，最多保留 1024 个，过期需重新读取列表。

## 开发与发行联动

- 增删工具、变更参数或调整入口时，同步网关、MCP 目录、配套 Skill 与设置页，并验证构建身份和核心归档。保持运行目录不变的更新应覆盖旧 stdio 进程收到列表变更通知、获取新目录和重新认证的流程。不能自动重放业务请求或恢复旧订阅与会话授权。
- 工具目录仅取自当前已认证网关的固定定义或本地随包定义。启动标识不得带入可执行程序或路径。配置文件存在、条目匹配、已发现工具和收到网关回执须分开陈述。
- 同一运行目录的启动路径变化使用 refresh 显示差异并显式确认，严格复用所有权、双锁、备份与事务规则。禁止自动接管其他运行目录的条目、更新用户自建 Skill 或修改第三方启动器。

## 适配器与未知结果

- 发现工具、连通网关与桌面唤起分别验收。通道被系统拒绝时返回 `HUB_ACCESS_DENIED`，不能推断应用已停止，不能自动更改启动器、权限或代理。页面点击、复制与系统接受打开请求只提供交接反馈，完成以网关回执为准。
- 原生打开限设置页显式点击。管理接口必须验证回环同源 Origin，只收回执，禁止接收 URL、应用路径、命令或指令文本。按回执和当前配对生成固定协议目标，一次回执最多派发一次，结果不明不重发。禁止 MCP 或 CLI 暴露此能力，禁止自动发送、批准或改动启动器。

- Claude Code 以默认用户级 MCP 条目为接入与验收基准。专用启动器不属于产品依赖。受限环境的拒绝与临时许可下的成功须分别记录，不据此要求其他用户改动启动器。见[排障](../../AGENT_ACCESS_DESIGN.md#client-troubleshooting)与[三端实测](../../AGENT_ACCESS_DESIGN.md#client-acceptance)。
- WorkBuddy → Codex → Claude Code，使用已核实的 stdio 配置位置；启动命令绑定当前 Python、随包启动器及同一 runtime，路径不依赖客户端 cwd。随包启动器 `scripts/tools/invoicehub.py` 须兼容客户端对 `.venv/bin/python` 执行 `realpath` 解引用的场景：仅在非虚拟环境且同核非符号链接 `.venv` 主次版本匹配时恢复其 `site-packages`，不影响打包发行版。正式版设置页默认以 `redacted`（脱敏视图）作为配对与规则首选项，不暴露面向排障的权限模拟器卡片。客户端名称只作显示，不参与信任判断。
- 安装/移除必须先零写 diff，再按领域锁 → 跨进程锁复核配置+Skill 内容哈希 CAS、lstat 与所有权。修改前时间戳私有备份；只改本条目，既有 Skill 不冒领。损坏 JSON/TOML、重复键、链接、用户改过本条目均拒写。
- 在首个客户端文件写入前持久化事务意图；普通失败只在文件仍为已知前/后像时回滚。崩溃或并发改写导致 pending / recovery_required 时停止继续安装，通过检测状态与私有备份人工核对恢复，不能自动重试或覆盖陌生内容。
- 凭据、化名密钥、适配器原配置备份及事务文件不进支持包、发布输入或仓库。管理 API 返回 diff 不包含其他 MCP 条目内容。

## 事件与活动审计（BE-P4-02）

- `events` 模块经 L0 配对和策略授权。事件查询仅使用配对且仍活动的目录和固定类型，事件头与正文物理分离。最长等待 60 秒，等待期间释放应用锁。吊销、关闭或策略/活动目录变化结束等待或订阅。
- 每个 stdio 客户端最多一个资源订阅，使用独立私有会话。只发送 URI 通知，订阅读取只返回事件头。资源订阅从批准时的库尾开始，历史由客户端按游标读回。
- 仅记录工具名、已验证的参数字段名、脱敏级别、耗时、状态以及本机会话/请求标识。活动只供管理 API 分页，支持包清除审计载荷与标识。见[事件与活动接口](../INTERFACES_AND_FLOWS.md#agent-events-activity)。

## 验收

运行 `test_agent_presets`、`test_agent_gateway`、`test_agent_policy`、`test_agent_adapters`、`test_mcp_stdio`，交叉回归 API、做账、单据、勾选、路径、银行脱敏、发布核心/身份/源码快照及装配/文档门禁。真实默认配置、Windows SID/管道与正式 BAT、浏览器前台、原生弹窗、三款客户端重启/批准界面和双平台成品须分别披露，合成回归不能冒充真机验收。
