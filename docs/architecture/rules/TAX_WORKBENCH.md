# 税务工作台与税务计算器规则

本页是 [AGENTS.md](../../../AGENTS.md) 按任务引用的强制功能规则；命中本专题时须在修改前完整读取。规则维护在本页，入口摘要不能替代正文。

- 适用问题：税务设计、公司绑定、Decimal、政策规则、CalculationTrace、自定义税率、公开法规知识库、12366 问答与税务 MCP 联动。
- 代码与验收定位：完整政策引擎仍为设计；公开知识库 K1 / K1.5（W0-4）、2026-12-15 公司三字段与公司级笔记（已合流本地 N2）及 2026-12-16 三源补齐与低门槛交互优化（`codex/tax-kb-three-sources-and-ux`，未合流 N2）包含后端底座（`storage/tax_kb_cache.py`、`storage/tax_kb_notes.py`、`services/tax_kb_providers.py` 含 36 省 `znhd:8443` 精确白名单 + 免登录总局法规库 `search5` 在线检索与 `.arc_cont` 正文净化 + 2 MiB gzip 解压 + 9 位 `ssjg` 官方编码 `12366` 办税日历、`services/tax_kb.py`、`api/routes/tax_kb.py` 20 条路由〔15 条全局 + 5 条公司级笔记〕、`test_tax_kb.py`、`test_tax_kb_notes.py`）及 Vue 3 起始页办税日历卡、双栏双标签阅读器与设置中心 `#tax-kb`（`frontend/src/{taxKbMarkdown.ts,stores/taxKb.ts}`、`TaxFilingCalendarCard.vue`、`TaxKnowledgeBase.vue`、`TaxKbReader.vue`、`TaxKbNoteViewer.vue`、`TaxKbNoteEditorModal.vue`、`TaxKbInsightModal.vue`、`TaxKbMarkdownView.vue`、`SettingsTaxKbPanel.vue`、`tax-kb.spec.ts`、`wave0_sources_taxkb_e2e.mjs`〔三外观〕），MCP 工具（`TAX-02`）有合成测试，真实公网站点全量联调另验；工作区 B8 手工基础见 company_tax.py、CompanyTax.vue 和 test_workspace_p2.py；任务导航税务设计行、docs/TAX_WORKBENCH_DESIGN.md、docs/TAX_ALGORITHMS_AND_POLICY.md、docs/TAX_POLICY_SOURCES_AND_REVIEW.md、docs/TAX_WORKBENCH_VALUE_AND_READINESS.md、docs/TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md。Python 模块目录（extraction/projections/monitoring/services/bookkeeping/runners/platform/release）相对 `src/invoice_hub/`，其余路径相对仓库根。
- 导航：[任务入口](../AGENT_TASK_MAP.md#task-tax) · [架构总入口](../../DEVELOPMENT_ARCHITECTURE.md) · [文件地图](../FILE_MAP.md) · [接口与流程](../INTERFACES_AND_FLOWS.md) · [数据与算法](../DATA_AND_ALGORITHMS.md) · [设计原因](../COMMENT_RATIONALE_MAP.md)。

## 税务工作台与税务计算器规则

### AUTO-04 本地只读证据（2026-12-14）

[电税后端](../AGENT_TASK_MAP.md#task-etax)只接受七类显式本地快照。凭据与红区完整模块名全局递归拒绝；短动作词只拦截键名、控制字段与独立动词值，放行只读证据字段里的正常业务描述；拒绝载荷不得回显或记录。先验身份切换与主体指纹再建锁，换绑隔离旧证据。任何未解除异常票阻断抵扣，只查固定关键词的本地缓存。缺清单、缺金额、无证据栏次均待复核。`warnings` 须明示目录 stale、never_built 与日期未识别，不得把过期缓存当作最新对平。调表与正式申报完全由人工完成。

仅 postfiling_receipts 可预演。确认按 DRAFT_WRITE_LOCK、B8 公司 bookkeeping_write_lock 顺序重验双版本、内容、目录和预览哈希。单文件不超过 2 MiB，损坏或链接拒写。保留手工测算与工资，退款不自动抵减。税种变更前把原税费字节原子备份为普通文件（不依赖硬链接），第二步失败用备份回滚。仅社保回写不递增税费 revision，也不创建或改写税费记录。中断标志存在时人工核查，不重放。不得接入外网或 MCP 写工具。前端工作台（`AutomationEtaxReadonlyView` / `etax/EtaxDesk`）同样只接受本地公司、拒绝服务器只读来源与裸数字金额、空值显式标为「未知 / 待核对」不冒零，换绑主体与确认回写均须 `WsModal` 二次勾选确认，超时/5xx/409 锁写并只读核查 `applied_previews` 绝不盲重试，错误提示零回显提交载荷。

- 完整税务工作台仍是设计阶段：其真值为[交互与架构设计](../../TAX_WORKBENCH_DESIGN.md)、[算法与政策规格](../../TAX_ALGORITHMS_AND_POLICY.md)和独立合成[原型](../../design/tax-calculator-prototype.html)。它们不注册 API、不读取公司资料、不进入 `web/` 或包资源清单；旧计算器 MVP 只保留在本机草稿，不属于 `main` 能力，也不得当作已验收基线引用。
- 按 D0—D5 分阶段实施，每阶段独立分支、独立验收，前一阶段集成后再开展依赖它的功能。正式实现时必须在同一阶段同步 API、前端消费、静态版本参数、build/package data 与握手能力清单；源码界面验证不等于双平台成品、原生窗口或申报结果。
- 金额、数量、税率一律以十进制字符串进入 Python `Decimal`；不得使用 JS `Number`、API float 或动态 `eval`。`null` 表示未知，只有“已确认当期无该事项”才是有证据的零。票面税额不是当期应纳，测算、已申报和已缴是三种独立状态；计算器不执行申报、付款或账套写入。
- 解释与结果必须同源：正面数字与背面解释来自同一次运行的 `CalculationTrace`，前端不得重算；解释失配必须阻断该结果，规则、快照或输入变化后旧结果与旧解释同时失效，且退出小计。
- 公司资料绑定是独立于 `TargetProfile` 的显式事实，默认为空；为空时不得读取当前 `watch_dir`、最近目录、父目录或会计软件。原生选择器只回填待保存草稿，检测与保存后才授权读取；切换 `watch_dir` 不得隐式改变税务公司，两者不匹配时禁止票据跨公司交接。
- 自定义税率固定标记 `user_assumption`，不得显示为官方适用规则、不得静默回退预设值、不得绕过资格校验；纳税人身份、小微、六税两费和教育费免征等资格必须逐项取证，未核实不得生成自动结论。
- 规则包必须由税务内容复核者确认适用范围、文号、有效期、公式和解释模板，并记录 `verified_at/coverage_through/review_status`，不能因为法律没有明确终止日就承诺无限期已核验。旧草稿中已核实的错误规则（营业账簿按本、宽泛产权税目、起征点比较符、过期依据等）必须在 D0 删除或替换，预期值取官方正文与独立手算，不得从被测实现反推。
- 只读归集不授权账套写入或报税；不得向页面返回内部绝对源路径，以 opaque evidence ID 展示相对名称和页/行定位；敏感数据不进入公共日志、源码、截图或测试夹具。
- 政策来源分级：只有 A 级官方原文（法律法规、财政部与总局公告及规范性文件）可以进入规则包；政策解读、答问、地方口径和电子税务局提示只产生待核对提示；咨询快讯只作线索；视频号与自媒体只进线索箱，永不进入计算链、解释模板或包产物。线索必须回溯到 A 级原文并完成签署后才能成为规则。
- 测算到申报之间的三项交付物与算法同等对待：申报表映射（绑定表式版本，改版后旧映射必须 stale 而不是继续显示行次）、征期与申报期限（记录来源与核对日期，未核验不显示推算日期，期限只作提醒不构成已申报证据）、留存备查清单（来自本次实际引用的规则与证据，不是通用模板）。
- 税费种认定是“这家公司该报哪些税”的第一判据，由用户导出或录入，不由目录内容反推；纳税人身份、优惠资格和认定信息以带生效期间的版本化事实保存，历史期间回放当时状态，不允许用今天的身份计算以前的属期。
- 输出边界：不生成税收筹划或节税方案，不替用户在多种口径中选择“更省税”的一种，不把测算表述为“应当缴纳”；风险提示只做事实对照。进项转出与分摊首轮不做自动计算，只接受已确认金额或返回 `needs_review`。
- 投入开发前按[价值评估与就绪度](../../TAX_WORKBENCH_VALUE_AND_READINESS.md)重新评估，并先写假设与停止条件。旧 MVP 草稿源码不在本工作树、stash 或 Git 历史中，D0 不得假定可直接迁入：先定位只读核对，不可得则按规格重新实现并用独立预期验收。
- 政策中心的交付形态只允许订阅提示、覆盖声明与版本差异，不自行撰写结论或解读；漏报必须可通过覆盖声明与可达性状态被检验，不得用“无更新”掩盖采集失败。没有固定复核人力时退回“不解读、只提示、只覆盖 A 级来源”的最小形态。

## 工作区 B8 手工基础（2026-11-17）

公司根税费记录与显式手工场景可按 P2 接入，不解锁政策自动计算。只接收十进制字符串/null，零需来源；申报、缴纳、测算独立。仅普通一般计税四项已确认输入可运行，按历史身份、月度正额与连续留抵校验，同一快照产生结果/解释；没有规则复核、表式映射/征期时不得生成对应结论。未知写响应只查询完整记录，不能自动重放或更新旧草稿。完整税务工作台阶段门禁继续适用。

连续手工假设的前期若因留抵不符、输入不足或身份不支持而无法计算期末留抵，后续月份须保持 `TAX_CARRY_UNRESOLVED / needs_review`，不能在下一个月重置为可计算，也不能通过缩短查询窗口绕过。修正前期后整段重算；没有 assessment 的断档终止连续段，新的手工段仍须显式确认期初，不据此补零（2026-11-19，`test_workspace_p2.py`）。

## B8.1 待复核候选与完整合计（2026-11-17）

`company_tax_rules.py` 的附加税/印花税来源与 Decimal 样例仅为未签署候选，reviewer/verified_at/coverage_through为空，不是可放行的规则包；实时 API 只返回候选说明，不调用其算术函数。教育费3%原文、地方适用、资格证据、有效期与表式舍入仍待复核。税率/计税依据未知不能填默认值；VAT手工税额净额不能冒称销售额。完整税费合计排除企业所得税，但其余每月叶节点缺任何一项都须null/needs_review，不能拿VAT已知小计代替。相关独立预期与来源见[核验记录](../../TAX_POLICY_SOURCES_AND_REVIEW.md#p3-review-candidates)。

## 公开知识库、12366 问答与 Agent MCP 联动边界（2026-12-03 修订）

税务工作台公开知识库采用**「联网优先按需访问 + 适量有界离线缓存」**（2026-12-03 修订，取代全量离线 SQLite 整包：缓存存于 `runtime/local_state/tax_kb/cache.sqlite`，默认 64 MiB LRU + 手动钉选豁免淘汰）与模式 1（三层预解读卡 + 外部 Agent MCP 深度问答，不内置大模型），详见[公开知识库与 MCP 设计](../../TAX_KNOWLEDGE_BASE_AND_MCP_DESIGN.md)（2026-12-06 起 K1 后端底座、2026-12-07 起 Vue 双栏阅读器与设置面板、2026-12-09 起 TAX-02 后端 MCP 工具组已在开发线实现；已接入三源适配器与页内审批，实站端到端和 K3/K4 仍待完成）。必须遵守：
- 联网仅允许按用户显式检索/阅读动作触发，硬编码官方域名白名单与防 SSRF 校验，严禁后台无人值守全网爬虫；**任何公网出站请求严禁携带公司名称、税号或业务账面明细**；断网降级为本地已缓存子集时须明确提示，禁止伪称已覆盖全部官方政策。
- 公开 Git 仓库与测试夹具不得提交大批量抓取的政策网页全文或 `cache.sqlite` 缓存库；本地缓存容量必须严格有界、可清空；HTML 正文入库/渲染前须清洗脚本防 XSS。
- 严格区分 `A_STATUTE`（法定/规范性原文）、`B_OFFICIAL_QA / B_INTERPRETATION`（12366 问答与官方解读）与 `ai_draft` 预解读草稿；C/D 级自媒体永不入库；B 级问答与 `ai_draft` 不得自动进入可计算规则包或视觉冒充官方定论；预解读实操/避坑条目须通过原文条款号存在性机检。
- 单篇政策经前端或 MCP 提供给外部 Agent 时必须全文直塞（不切片防漏“但书”）并置顶返回关联的修订/废止/部分失效关系，离线且未缓存时返回显式错误而不是残缺文本。
- K1 后端实现约束（2026-12-06；2026-12-08 补充）：检索/打开全文/`probe=true` 之外不联网；新增官方入口或主机须先实站核验并补合成夹具，测试禁止连公网；公开知识库更新必须保持**免登录、零 Chrome 桥接**（严禁依赖已登录电子税务局会话或后台批抓全库）；启用统一「税费知识库」`znhd.<省>.chinatax.gov.cn:8443` 时仅放行精确枚举的 36 省公开主机（禁止通配符）、gzip 解压严格上限 2 MiB、出站检索词过零 PII 校验，且页面文字不推断效力状态与修订关系（默认 `UNKNOWN`、无关系），无文号的非 12366 页面一律 B 级；公司清单不可读时停止联网。
- 税务知识 MCP 工具归属 L0 只读并严格遵守 `AGENT-01` 脱敏与范围控制；严禁由大模型口算税额、替具体公司拍板优惠资格或生成筹划/节税方案，涉及具体金额测算须外包给后端 Python `Decimal` 确定性引擎。
- 全局外部 Agent 解读留存边界（2026-12-08 补充）：全局 `.md` 解读笔记存于 `runtime/local_state/tax_kb/notes/*.md`，与 `cache.sqlite` 物理分离（清缓存不删除、不进公开 Git 树；2026-12-15 在 `codex/v1.2-closure` 另建独立公司资料夹笔记域见下方），写入前须过防企业 PII 校验；单篇导读卡经 `put_insight` 强制 `clause_ref` 逐字存在性机检；外部 Agent 仅可提交待确认提案（`propose_tax_*`）；当前后端用 `agent_tax_proposal` 任务提供 approve/deny 管理 API，批准后才落盘，税务页有纯文本审批卡片，N1 全局审批与税务页共用请求锁，未知结果只读核查原请求。全局审批与管理界面已有合成 Chrome 回归记录，真实客户端联调另验；过期与重启任务必须分别终结为 `proposal_timeout` / `approval_interrupted`，不恢复写入；打开笔记须核对所引法规哈希与修订/废止状态并在变化时显式告警；所有导读卡与解读笔记永远只作 `ai_draft` / `human_reviewed` 辅助参考，不得自动升格为 A 级规则包或进入算税链。

- 2026-12-15（TAX-01 维度与公司级笔记 / AUTO-04→02 衔接，已合流本地 N2）：公司清单可选 `region_code`（ASCII 6 位数字字符串，拒收非字符串与全角数字）、`accounting_standard`（`small_business` / `enterprise`）、`industry`（≤60 非控制字符含拒 `\x7f`），创建/检测预校验（`company_detection.py` 建目录前）/更新/读回统一校验；`company_matches` 按本地精确地区码 + 本省 `XX0000` + 全国 `000000` 与 `taxpayer_label`/`accounting_standard_label`/`industry` 字面文档标签命中，缺失维度继续列入 `unavailable_dimensions`（税费种认定仍未知），只读本地缓存、不联网、不推断。公司级解读笔记存于 `<公司资料夹>/税务解读笔记/*.md`，沿用同一 Frontmatter、`PUT`/可选 `DELETE ?revision=` CAS、`stale_refs` 与 `[依据：...]` 规则，强制经 `company_views.require_local_source` 拦截只读服务器来源（`409 TAX_KB_COMPANY_SOURCE_READONLY`）、按规范目录共享 `RLock` 防并发 CAS 失效、回收站失败拒降级永久 `unlink()`（`409 TAX_KB_NOTE_TRASH_UNAVAILABLE`）、在 `exists()` 前检查悬空与祖先符号链接、拒空串 `company_id=""`（404）与 JSON 重复键（400）、写成功后再执行全局 `pin_related_docs`；前端显式传递 `noteCompanyId` 并在打开编辑器时快照 `draftCompanyId` 漂移锁存。公司级允许含本公司名称与税号，全局笔记零 PII 校验绝不放宽。单票草稿 `DraftPlan.vue` 只读展示本公司电税 `state.snapshots.credit_quota`（重载先清旧值、卸载防晚到、非本期标警示、遇 `ETAX_RECOVERY_REQUIRED` 给独立提醒），不自动填入 `available_credit`、不写入开票档案。
- 2026-12-16（TAX-01 三源补齐、起始页办税日历与低门槛交互，`codex/tax-kb-three-sources-and-ux` 未合流 N2）：补齐三源闭环——① 总局法规库通过白名单 `www.chinatax.gov.cn/search5/search/s`（单栏目 `政策法规`）免登录在线检索，仅对精确白名单主机升级 `http://→https://` 并再经 `validate_url()` 校验，详情页优先提取 `<meta name="ArticleTitle">` 与 `<div class="arc_cont">` 正文；② 修复全部 36 省 `12366` 办税日历官方 9 位 `ssjg` 编码、支持地市 6 位码回退所属省并按当月截止优先排序；③ 检索新增 `scope=auto|online|local`（`local` 严格跳过上游网络），前端在起始页无打开标签时顶部挂载 `TaxFilingCalendarCard`（欢迎区整体下移，离线态提供一键开启联网不自动外连）并在侧栏提供常驻直达按钮，知识库默认「全部（法规 + 问答）」页签、提供顶部一键离线切换与搜索栏显式「联网 + 本机 / 仅查本机」开关，阅读器右栏首屏置顶 3 步免配置 AI 辅助卡并默认附带原文全文（仍保留 `doc_id` 与 MCP 提示及 A/B 权威隔离）。
