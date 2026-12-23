# 本机 Agent 接入规则

## 2026-12-19 网银文字 PDF 与回单字段核对

bank 模块只有 `invoicehub.bank_layout_preview`。必须指定含活动目录的公司、活动目标及公司银行版式页面签发的临时 file_ref，不接受路径、交易值、固定账号或写入动作。拒绝仅摘要模式及期间参数。脱敏只返回列特征和机器字段，完整模式也不返回原始交易。通过校验的映射仅可暂存于进程内预览缓存，试算计划不得保存，页面带入后重新解析并由用户明确确认。

适用：BE-P4-01 / AGENT-01 的 MCP、CLI、配对、策略、脱敏与适配器。先完整读取 [AGENTS.md](../../../AGENTS.md)、[设计 §1–7、§9](../../AGENT_ACCESS_DESIGN.md)与[任务行](../AGENT_TASK_MAP.md#task-agent-access)。BE-P4-02 已接入事件订阅与活动审计。L1/L2 写工具继续暂缓。

## 通道与业务边界

- `AgentGateway` 挂在 `app.state.agent_gateway`，由 FastAPI lifespan 启停；管理路由独立于业务 HTTP 路由，不给 `AppState` 加门面。MCP 和单次 CLI 共用本机通道、身份、策略与领域服务。
- macOS/Unix 使用 `runtime/local_state/agent/gateway.sock`，目录 `0700`、socket `0600`，双方校验 peer UID。Windows 使用当前用户 SID 的 protected DACL Named Pipe，拒绝远程客户端并校验双方进程 SID。禁止 TCP 降级，也不放宽 `_require_same_origin_write`。
- 启动只清理同属当前用户、私有权限、连接明确被拒且 inode 未变的 stale socket；活动或结果不明确的端点保留并拒绝第二实例。取得端点后，遗留 pending 授权标 `approval_interrupted`，不自动恢复调用或重提。
- 基础业务工具目录封闭为 15 个 L0（与税务工具分组独立）：health、list_invoices、invoice_detail、selection_summary、cost_view、consistency_report、document_preview、business_dossier、bookkeeping_state、vouchers、accounts、mapping_rules_preview、bridge_status、get_task、bank_layout_preview。禁止动态方法、SQL、路径执行及原生打开、选择器、回收站、shutdown、update、真实账套 apply。
- 每次调用必须携带当前 `target_id`；公司只能指向包含活动目录的已登记公司。`period` 当前仅在发票列表支持，转换为同一服务的日期过滤；其他工具携带期间时拒绝，不能返回未过滤的全年数据。任务读取要求任务具有相同 `target_id`，授权任务还须属于当前 Agent。
- 金额、数量、税率直接复用既有领域服务的 Decimal 结果，不另写公式或第二套投影读取；未知继续为空。只读允许既有服务更新可重建读取缓存，不允许改变业务文件。

## 配对、规则与返回数据

税务工具仅在公开法规返回分组保留原文和来源字段，私有笔记、导读与公司自由文本继续脱敏。先执行字段禁用。提案按配对来源记名，仅所属 Agent 可查任务。临时访问判定只绑定该次提案，批准前重验规则判定与版本，不能替代保存批准。

- 配对先零写 preview，再生成 5 分钟有效的一次性确认码；确认在领域 RLock → `bookkeeping_write_lock` 下复核 revision / preview hash / 无链接路径后提交。长期令牌与 HMAC 密钥只进私有文件；SQLite 只存令牌哈希及元数据。规则、吊销也使用同一双锁与 CAS；损坏设置或凭据保留原状并拒写。
- 默认无规则为 ask；先取最具体规则，同等具体程度按 deny > ask > allow，字段关闭取并集、限额取最小值。明细粒度为 summary_only / redacted / full，不能用较低粒度的 allow 读取更高粒度。
- ask 任务只保存工具名与范围，默认等待 10 分钟，支持 once / session / hour / always / deny；hour / always 落设置，session 仅当前会话有效。超时携带 request_id，查询既有回执，不自动重提。吊销使活跃会话失效并关闭通道。 税务提案另用 `agent_tax_proposal`：只接受 approve/deny，预览正文由服务端闭包绑定；批准前不写笔记/洞察，批准时复核策略 revision 与 TargetProfile，笔记再校验 PII、法规快照与 CAS。批准先持久化 `proposal_approving`，税务页未知响应查询同一回执、不重发；过期提案在审批列表读取或新提案入队时终结为 `proposal_timeout` 并释放名额；重启时 pending 任务标记 `approval_interrupted`；approving 任务先按 request ID 查目标存储收据，有则恢复为 `proposal_saved`，无则标记 `approval_interrupted`，绝不自动重放。笔记将收据与正文原子替换，导读卡将收据与数据放入同一 SQLite 事务。
- 服务调用前后校验活动 target、身份与策略 revision；等待期间新增 deny 仍阻断，读取期间策略变化按 `STALE_REVISION` 拒绝返回。
- 返回载荷单独过滤，不改业务投影。HMAC 复用 `bank.RedactedView`；仅白名单数值/日期/机器 ID 保持字面值，未知自由文本丢弃、动态键化名，扫描命中敏感值则 `REDACTION_BLOCKED`。summary_only 只含结构合计，不含明细数组。full 仍遵守 denied_fields。
- 单页 ≤200、规则 max_rows ≤200、每日调用计数持久化；最多 16 个通道/会话/待审批，内部单帧 ≤2 MiB。路径代号仅在当前会话内反解，最多保留 1024 个，过期需重新读取列表。

## 适配器与未知结果

- WorkBuddy → Codex → Claude Code，使用已核实的 stdio 配置位置；启动命令绑定当前 Python、随包启动器及同一 runtime，路径不依赖客户端 cwd。客户端名称只作显示，不参与信任判断。
- 安装/移除必须先零写 diff，再按领域锁 → 跨进程锁复核配置+Skill 内容哈希 CAS、lstat 与所有权。修改前时间戳私有备份；只改本条目，既有 Skill 不冒领。损坏 JSON/TOML、重复键、链接、用户改过本条目均拒写。
- 在首个客户端文件写入前持久化事务意图；普通失败只在文件仍为已知前/后像时回滚。崩溃或并发改写导致 pending / recovery_required 时停止继续安装，通过检测状态与私有备份人工核对恢复，不能自动重试或覆盖陌生内容。
- 凭据、化名密钥、适配器原配置备份及事务文件不进支持包、发布输入或仓库。管理 API 返回 diff 不包含其他 MCP 条目内容。

## 事件与活动审计（BE-P4-02）

- `events` 模块经 L0 配对和策略授权。事件查询仅使用配对且仍活动的目录和固定类型，事件头与正文物理分离。最长等待 60 秒，等待期间释放应用锁。吊销、关闭或策略/活动目录变化结束等待或订阅。
- 每个 stdio 客户端最多一个资源订阅，使用独立私有会话。只发送 URI 通知，订阅读取只返回事件头。资源订阅从批准时的库尾开始，历史由客户端按游标读回。
- 仅记录工具名、已验证的参数字段名、脱敏级别、耗时、状态以及本机会话/请求标识。活动只供管理 API 分页，支持包清除审计载荷与标识。见[事件与活动接口](../INTERFACES_AND_FLOWS.md#agent-events-activity)。

## 验收

运行 `test_agent_gateway`、`test_agent_policy`、`test_agent_adapters`、`test_mcp_stdio`，交叉回归 API、做账、单据、勾选、路径、银行脱敏、发布核心/身份/源码快照及装配/文档门禁。真实默认配置、Windows SID/管道与正式 BAT、浏览器前台、原生弹窗、三款客户端重启/批准界面和双平台成品须分别披露，合成回归不能冒充真机验收。
