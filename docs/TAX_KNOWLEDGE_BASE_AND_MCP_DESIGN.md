# 税务工作台公开知识库、12366 业务问答与 Agent MCP 联动设计与开发记录

> **2026-12-21 设计新增（未实现）** 新增 [§5.4 财税双路检索编排、固定提示词（MCP Prompts）与「试试这样用」引导设计（TAX-06）](#tax-06-prompts-and-qa-design)，在保持 L0 只读、按需联网与零内置模型边界的前提下，规划 MCP 标准 `prompts` 原语、`invoicehub.get_tax_calendar` 只读工具、增强版 `SKILL.md` 双路（A 级法规 + B 级 12366/统一库问答）检索编排及设置页/知识库「试试这样用」一键复制提问卡；对应待办见 [TAX-06](PRODUCT_BACKLOG.md#tax-06)。

> **2026-12-18 开发线现状** 统一税费知识库、总局法规库 `search5`、12366 办税指南/税法查询/办税日历、TAX-03/04/05 与 TAX-02（8 个税务 MCP 工具与全局/页内审批）均已合流本地 N2（未合入 `main`）。总局、江苏、上海为重点验证范围。下文早期方案保留原决策时间，当前实现和限制以[本次核验记录](#tax-04-verification)、[接口](architecture/INTERFACES_AND_FLOWS.md)和[实现状态](../IMPLEMENTATION_STATUS.md)为准。

> **实现进度（2026-12-09）**：TAX-02 开发线已接入 8 个后端税务 MCP 工具、`agent_tax_proposal` approve/deny API 与税务知识库最小纯文本审批卡片；法规全文、笔记 PII/CAS/法规快照及审批超时有合成回归。真实浏览器审批、真实站点和 WorkBuddy/Codex/Claude Code 端到端仍未完成，详见 [实现状态](../IMPLEMENTATION_STATUS.md) 与 [TAX-02 backlog](PRODUCT_BACKLOG.md#tax-02)。

> **实现进度（2026-12-07；2026-12-08 实站核验更新）**：Phase K1 后端底座（有界缓存、白名单提供方、服务与 `/api/v1/tax-kb/*` 路由）及 Vue 3 双栏阅读器与 `#tax-kb` 设置面板（`TaxKnowledgeBase.vue`、`TaxKbReader.vue`、`TaxKbInlineRuns.vue`、`SettingsTaxKbPanel.vue`、`taxKbMarkdown.ts`、`stores/taxKb.ts`，入口位于 `/workspace/tax-kb` 与「做账 › 税费」子标签，设置位于 `#tax-kb`）已在开发线实现，接口见[接口与流程](architecture/INTERFACES_AND_FLOWS.md)；2026-12-08 已通过免登录只读实测核验统一「税费知识库」（`znhd.<省>.chinatax.gov.cn:8443/znhdzsknsrd` 含政策法规/问题解答/常用资料/表证单书/办税指南与 `答复依据`）、`fgk.chinatax.gov.cn` 与 `12366.chinatax.gov.cn/bsfw/calendar/getCalendarListForMonth` 可用纯 Python 按需直连（无需登录电税、无需 Chrome 桥接），官方在线适配器接入（含 `:8443` 白名单与 gzip 限额解压）及 K1.5/K2/K3/K4 仍待实现。
>
> 2026-12-01（**2026-12-03 架构修订**：知识库由“全量离线 SQLite 整包”调整为**“联网正常访问为主 + 适量有界离线缓存”**；**2026-12-08 补充决策**：① 纳入**全局外部 Agent 解读文件留存与双栏双标签对照阅读**——先全局 `runtime/local_state/tax_kb/notes/*.md` 与单篇 `put_insight` 写入/查看闭环，暂不写入各公司资料夹；② 确认公网检索采用**免登录官方三源直连、零 Chrome 桥接、严禁依赖登录态电税自更新**）· 本文为 `v1.0.0` 上线后税务工作台的最新架构演进提案，**不代表已实现产品能力**。现行能力以[实现状态](../IMPLEMENTATION_STATUS.md)、[税务规则](architecture/rules/TAX_WORKBENCH.md)与源码（`services/company_tax.py` B8 手工基础）为准；待办拆分见[未来工作总览 TAX-01 / TAX-02](PRODUCT_BACKLOG.md#tax-01)与[后端 Codex 开工规格](POST_V1_BACKEND_CODEX_SPEC.md)。
>
> 配套阅读：[税务工作台设计](TAX_WORKBENCH_DESIGN.md) · [算法与政策规格](TAX_ALGORITHMS_AND_POLICY.md) · [政策来源与核验](TAX_POLICY_SOURCES_AND_REVIEW.md) · [价值评估与就绪度](TAX_WORKBENCH_VALUE_AND_READINESS.md) · [Agent 接入设计](AGENT_ACCESS_DESIGN.md) · [自动化工作台与财税专业化设计](AUTOMATION_WORKFLOWS_AND_SPECIALIZATION_DESIGN.md)。

---

<a id="tax-04-verification"></a>

## TAX-04 公开协议核验（2026-12-16 至 2026-12-17）

2026-12-16 使用独立、未登录的 Chrome 和只含通用关键词的公开请求抽查。仅记录协议、数量和匹配情况。以下数字是当天样本，官网后续更新会改变命中数与顺序。公开页面检查和隔离合成回归分开进行。

### 总局、江苏、上海优先核对

在隔离的本机应用中逐一选择范围，输入“增值税”，各读两页，每页 10 条。三个范围均能打开第 2 页中的一篇原文，再按栏目浏览表证单书，打开其中一项，看到 1 条附件信息，最后切至本地缓存重开同一篇。地区顺序只影响选项排列，不改用户保存的默认地区。

| 应用检索范围 | 公开数据节点与 `Zsqy` | 补充核对 |
|---|---|---|
| 总局 | 北京 `[12703]` | 官网总局范围首屏与应用标题匹配 10/10。北京站只承担请求，不增加北京地方范围。 |
| 总局 + 江苏 | 江苏 `[12703,12717]` | 另读江苏年度缴费工资申报问答。江苏电税入口与知识库网页在本次环境返回 403，无法比对网页首屏。官网按钮明示北京参考，查询数据不切换到北京。 |
| 总局 + 上海 | 上海 `[12703,12716]` | 另读上海本地问答。官网需同时勾选总局和上海，首屏标题匹配 10/10。 |

同词翻页时，江苏总数曾从 359 变为 515，上海曾从 4473 变为 4475。界面沿用新页总数并提示可能有遗漏或重复。单次匹配不保证官网排序或总数长期固定。

2026-12-17 用最新服务和空缓存补测五个栏目。政策法规按主题“征收环节”（38427）浏览，其余四个栏目按栏目浏览。三个范围的 15 组首屏各返回 10 条，逐条核对站点与栏目，再逐组打开首篇，确认标题匹配、正文非空、仅本机重开内容一致。这 15 篇均标为全国，江苏、上海的地方资料另由上表所列问答覆盖。

| 本次返回的官网总数 | 政策法规指定主题 | 问题解答 | 常用资料 | 表证单书 | 办税指南 |
|---|---:|---:|---:|---:|---:|
| 总局 | 11 | 10638 | 408 | 374 | 197 |
| 总局 + 江苏 | 11 | 11460 | 450 | 378 | 200 |
| 总局 + 上海 | 12 | 11584 | 478 | 504 | 197 |

表内为官网在本次请求返回的总数，只读取各组首页及样本正文。结果不能用于推算地方独有资料数量。

### 预览复测与解读交接（2026-12-17）

隔离配置下，依次用“增值税”查询各站第一页、切换栏目、原样重复最后一条。下表记录本机 API 往返时间，单位为毫秒。前三列均返回在线结果，最后一列命中有效快照。每个格子仅测一次，含当时网络延迟，不含浏览器绘制。

| 查询范围 | 首次查询 | 政策法规 | 问题解答 | 重复问题解答 |
|---|---:|---:|---:|---:|
| 总局 | 3029 | 1014 | 1072 | 11 |
| 总局与江苏 | 3385 | 1246 | 937 | 10 |
| 总局与上海 | 3331 | 1763 | 1328 | 12 |

常用词栏末尾的“+”管理浏览器本地词表。输入、保存、删除不发起检索，点词才按当前查询范围提交。自定义词最多 20 个，每个最多 30 个字符。存储失败须提示并保留原列表。

复制内容先提示修订、废止和旧副本，再交付原文。回填模板依据文档元数据生成地区和税种，缺失时不补猜。精简提问依赖同一运行实例的 `invoicehub.get_tax_policy_full`，需要当前 `target_id` 和对应 `doc_id`。核对工具目录、网关配对和文档可用性须分别取证。本次用配置所指的脚本在临时目录完成初始化并列出该工具，未在真实 WorkBuddy 对话中调用。

### 检索、分页和原文

| 来源 | 实站样本与实现范围 |
|---|---|
| 统一税费知识库 | 官网通过 `getZzksyUrl` 加载本省 `znhd:8443`。检索使用 `search/v1/listKnowledge` 的 `PageNumber/PageSize` 与 `Response.Data.{PageNumber,PageSize,Total,List}`。主库页面每页 10 条。官网默认范围为总局。选省后要在官网同时勾选总局和当地，才与应用范围一致。北京、上海用“增值税”在上述范围分别返回 520、4473 条。两地各取前两页，提供方和官网响应的 40 个 ID 及顺序逐一相同。 |
| 统一库详情 | 隔离 Chrome 打开旧的 `/znhdzsknsrd/?id=…&field=…` 时进入索引。点击北京检索结果后，实际原文地址为 `/znhdzsknsrd/detail?id=…`。保留前者作本地键，按已校验的主机与数字 ID 生成后者。政策法规的 `fwzh/fwrq` 提供文号和发文日期。同一条目开头的注释可能引用其他文件，不得拿引用文号当作自身文号。仅见创建或更新时间时留空。 |
| 12366 办税指南 | `POST /bsznBLH/getbsznList` 发送 `bt/pageIndex/pageSize`，读取 `json.searchResultVO` 中的 `cupage/totalRow/pageContent` 及 `BH/BT/FBSJ`。“增值税”返回 25 条，两页分别 20 和 5 条。详情 `GET /bsznBLH/getOneBszn?bh=…` 取 `.articletitle` 的一级标题和明确的发布日期、`.articlecon` 正文。样本出现目录与详情日期不一致，阅读后优先展示详情日期。 |
| 12366 税法查询 | `POST /sscx/search` 发送 Base64 UTF-8 `keywords`、`page/pageSize`，读取 `cupage/totalRow/pageContent`。“增值税”返回 2195 条，前两页各 20 条。法规显示 `ZLBFRQ`，其他类别显示 `ZLFBRQ`，混合查询不再透传统一的发布日期排序。浏览器 `/sscx/detail?code=…&flag=…` 样本只含空正文容器，应用按官方页面使用的 `POST /sscx/toDetail` 读取 `bean`，核对 `ZLCODE/ZLFLAG` 后解析正文与元数据。不把问答引用的文号当作自身文号。`flag=5` 按表证单书专页及动态数据校验，见下文。 |

三源分别抽查第 2 页中的一条公开资料，完成应用服务检索、读取和本地重开。主库该次另用每页 20 条的 API 参数抽查政策文号。各单源沿用官网分页，自定义排序限本页，日期缺失置后。综合检索和兼容 `auto` 保持有限候选合并。未启用后台翻页或全文抓取。

### 目录、效力与附件

- 统一库的 `getAllGroupList` 返回地区树。`queryCLassesTree` 提供业务根 37290 与场景根 37291，含根分别 1367 和 796 个节点。总局、江苏、上海各读到 2163 个节点。业务用 `Ztfl=[[id],[]]`，场景用 `Ztfl=[[],[id]]`。北京站样本主题 38427 共 11 条，两页分别 10 和 1 条，场景 38612 返回 29 条。只允许从当前站点有效目录选取，未选择栏目或指南事项时不触发空词浏览。
- 统一库政策法规的 `yxx=963/964/965/966` 分别展示全文有效、已修改、全文失效、全文废止。已修改无法确定剩余效力，保留 `UNKNOWN`。统一库 `materialList` 核对未删除标记、名称与固定下载路径。法规抽样 3 项附件，表证单书抽样 1 项。
- 12366 的 `getbxznMlList` 返回 15 项，`getbsznList` 传 `mlbh`。列表 `MLBH` 为空时，核对 `MLMC` 路径或已确认的“清税注销-税务注销”别名。“信息报告”样本 37 条，前两页各取 10 条，首篇识别 11 个事项小节。
- 12366 的 `toFjList` 按所选编号核对 `fileglid` 与数字文件编号。法规样本含 10 项附件。一次问答的附件清单单独失败，正文仍可读，另一个“附表”样本详情超时。附件仅保留名称、可选大小与链接，未拉取二进制文件。引文从官方父文档解析，主动点击后才核对并读取。
- 目录最多保留 4 份、30 分钟，不加入文档候选。v3 普通打开时在事务中增列并更新版本，失败回滚。AUTO-04 只读查询不迁移。新列表明确改变原文日期、标题或效力时，标记已缓存的同篇正文过期。用户打开时才刷新，旧副本继续标为过期。

### 从检索到核对原文的合成验收

- 在主源检索时，结果栏显示总局或总局加当地的范围，站点名称独立列出。综合检索、政策原文与实务问答只展示部分候选，页面提示切换至可逐页查阅的来源。
- 使用合成法规、问答、常用资料、表证单书和指南检查标签及文号。五种外观的 1440×900 与 390×844 首屏均可见首条标题及阅读按钮。测试从顶部按回车跳至末页，再从页尾回到首页。
- 阅读上海站第 2 页第 15 项后返回。第 16 项第一次只返回标题，页面显示该条目的官网详情链接。点击重试可读正文，返回时焦点定位第 16 项。这个失败场景由离线夹具模拟。

### 36 地直达复核

36 地分别在未登录 Chrome 打开电税入口，核对可交互页面、对应站点接口及“增值税”首屏 10 个标题。常规抽查使用官网默认的总局范围，未逐站完成地方范围比对。深圳本次通过，已加入直达。

| 本次观察 | 地区 |
|---|---|
| 13 地通过并开放直达 | 北京、深圳、山西、辽宁、上海、福建、厦门、河南、广西、海南、云南、甘肃、青海 |
| 外壳返回 200，未确认可用列表 | 内蒙古、广东、湖北、重庆、贵州 |
| HTTP 412 | 天津、河北、吉林、黑龙江、宁波、安徽、山东、青岛、湖南、宁夏、新疆 |
| 其他非成功响应 | 浙江与江苏 403、大连 510、西藏 404 |
| 空响应或超时 | 江西、四川、陕西 |

全国使用北京站的总局范围。2026-12-17 根据预览反馈，检索与设置只列总局、江苏及已通过的 13 地。江苏查询使用江苏数据节点，网页明示北京参考。其余 22 地不再列入查询菜单。历史笔记和月历仍能读取原地区，旧默认值需用户主动改选并保存才会变更。入口状态只代表本次环境，不能据此推断某地业务停服。浏览器固定地址与服务端白名单独立，服务端未开放 `etax.*`。出站沿用防 PII、公开地址校验、禁止 POST 跳转及 2 MiB 解压上限。

后续优先复查江苏网页，再检查其他未通过站点。没有验证每篇文件、全部页次、税种代码表及所有地区适用范围。

### 12366 税法查询脚本交叉核对

2026-12-16 只读检查官方 `zsk_search.js` 后确认，列表脚本对 `ZLFLAG == '1'` 使用 `ZLBFRQ` 显示发文日期，其它类别使用 `ZLFBRQ`；`ZLSFYX` 的 `0/1/2` 分别显示为有效、全文无效、部分有效。`flag=5` 的浏览器详情路由为 `/sscx/bzdsDetail`。另以通用关键词读取一个公开法规的搜索行与 `toDetail` 响应，确认 `ZLFWDW`、`ZLDQMC`、`ZLSZ`、`ZLSXRQ`、`ZLWXYY` 等键出现在该详情结构中，法规样本的 `ZLBFRQ` 为 `2007-02-14`，`ZLFBRQ` 为 `2012-10-23`。

提供方现按法规类型映射 `ZLBFRQ`，按其它类别映射 `ZLFBRQ`，并把已确认的 `ZLSFYX`、`ZLSXRQ` 与 `ZLFWDW` 写入既有缓存字段。样本中的 `ZLDQMC` 是多个地区的名称，`ZLSZ` 是代码值，二者仍需官方对照表后才能转成地区码或税种标签。页面仅展示 `ZLDQMC` 原文，`ZLWXYY` 在无效或部分有效时作为说明保存。混合类别采用本页排序。

以“申报表”检索 `flag=5` 样本，`toDetail` 返回表证单书，提取非交互表格正文 1008 字，支持本地重开。核对列表标题、编号、类型、表证单书分类和表格标题，保留 `/sscx/bzdsDetail` 作为浏览器入口。不按政策原文分级，不推断效力。另一条超时样本仍需复查。

## 1. 背景、已确认决策与「双核」定位

### 1.1 为什么重构原政策中心与问答路径

此前在[价值评估与就绪度](TAX_WORKBENCH_VALUE_AND_READINESS.md)中已识别出中小企业财会人员最真实的涉税痛点：不是“加减乘除算得慢”，而是**政策多变不知何时变、查不到准确文号条款、官网原文晦涩难懂、网传解读满天飞分不清权威度**。原设计卡在两个现实瓶颈上：
1. 若纯靠持续人工撰写政策解读，运营成本极高，缺少固定复核人力时只能退化为空列表；
2. 若在个人桌面端塞入全量历史政策全文离线数据库，不仅对客户端本地存储与维护包体要求过高，且绝大多数企业实际只关心当前属地与高频税种；但完全不缓存又会导致断网、重复翻看同文件或官方站短时抖动时体验中断。

因此采用**「联网正常访问为主 + 适量有界离线缓存 + 外部 Agent MCP」**的**「双核驱动」**架构：

- **确定性算税核（Deterministic Engine）**：继续由 Python `Decimal` 纯函数 + 人工复核签署的 A 级规则包承担（B8 手工基础 → D0–D3 完整引擎、申报表行次映射、征期日历、留存备查清单），保障每一分钱可复算、可审计。
- **公开知识库与专业问答核（Knowledge & Q&A Engine）**：日常联网按需直接查询公开官方法规源（A 级）与 12366 官方问答（B 级）（并预留轻量公共索引接口），将最近查阅、高频命中与用户“收藏钉选”的条文及三层结构化要点存入**适量有界本地 SQLite 缓存**（默认 64 MiB，LRU 自动回收）；再通过 **MCP L0 只读工具** 将完整法规原文、关联问答、本公司脱敏税务画像与确定性算税能力提供给外部 Agent（WorkBuddy / Codex / Claude Code），在不内置大模型的前提下提供高专业度、低幻觉的实务解答与带教。

### 1.2 已确认架构决策（2026-12-03 修订）

| 决策项 | 已确认选择 | 设计约束与演进预留 |
|---|---|---|
| **1. 知识库获取与缓存模式** | **免登录公网官方三源按需访问 + 适量有界离线缓存（零 Chrome 桥接、零登录门槛）**（2026-12-03 修订缓存；2026-12-08 实站核验确认） | 不向客户端分发大体积全量历史 SQLite 整包，也不要求用户登录电子税务局或启用 Chrome 桥接；默认通过受严格白名单与防 SSRF 约束的 `OfficialWhitelistProvider` 按需免登录直连：**① A 级主源** `fgk.chinatax.gov.cn` / `mof` / `npc` / `gov.cn`；**② 全景实务源** 36 省市统一「税费知识库」公开节点 `znhd.<省>.chinatax.gov.cn:8443/znhdzsknsrd`（涵盖政策法规/问题解答/常用资料/表证单书/办税指南与 `答复依据` 关联，单个省级节点即含总局与本地 6.3 万余条公开知识）；**③ 征期日历源** `12366.chinatax.gov.cn/bsfw/calendar`（`getCalendarListForMonth`），写入 `runtime/local_state/tax_kb/cache.sqlite`（**默认 64 MiB、16–256 MiB 可调 LRU + 钉选豁免淘汰**）。**任何出站查询严禁携带企业名称、税号或账面明细**；断网平滑降级本地缓存子集。 |
| **2. AI 解读与实时问答模式** | **模式 1：静态三层预解读卡（按需生成/缓存） + 外部 Agent MCP 深度问答** | 遵守[Agent 接入设计 §2](AGENT_ACCESS_DESIGN.md#2-目标与非目标)“软件本身不内置大模型”边界，零额外模型 API 成本；已缓存或远端索引预生成三层要点秒开展示，深度追问与跨文档分析直接由已配对的 WorkBuddy / Codex / Claude Code 经 MCP 承接。应用内 BYOK / 本地 Ollama 流式侧边栏仅作未来 Phase K4 可选扩展位，不纳入首期范围。 |
| **3. 外部 Agent 解读留存与系统内阅读（2026-12-08 补充：先全局）** | **双轨留存：单篇 `tax_kb_insights` 结构化导读卡 + 全局 `runtime/local_state/tax_kb/notes/*.md` 解读笔记** | ① **先全局、暂不写公司目录**：跨公司可复用的实务解读优先保存在本机全局笔记目录，与 `cache.sqlite` 物理隔离（清缓存不丢失），按公司资料夹归档留待后续阶段；② **零 PII 与防漂移**：全局笔记写入前强制过防企业 PII 校验（禁存公司名、税号、票号、金额），打开时自动比对所引法规 `content_hash` 与修订/废止状态并标出过期告警；③ **权威隔离**：导读卡与全局笔记永远保持 `ai_draft` / `human_reviewed` 辅助状态，永不自动升格为 A 级计税规则。 |

---

## 2. 系统总体架构分层（联网按需 + 有界本地缓存双核架构）

系统拆分为四个解耦层级，严格保证“公开查文不传企业隐私”、“缓存容量严格有界可清理”、“离线降级诚实披露不误导”、“公开知识数据与公司私密数据物理隔离”：

```mermaid
flowchart TB
    subgraph L1["① 在线官方源与可选轻量索引（公网按需查询，仅传脱敏关键词/文号）"]
        A["A 级官方白名单源<br/>fgk.chinatax.gov.cn / mof / npc / gov.cn"] --> PRV["TaxKnowledgeProvider 抽象层<br/>OfficialWhitelistProvider（默认直连）/ 可选 RemoteIndexProvider"]
        B["B 级免登录实务与日历源<br/>znhd.<省>.chinatax.gov.cn:8443（统一税费知识库5栏目）<br/>+ 12366.chinatax.gov.cn/bsfw/calendar（办税日历）"] --> PRV
        R["可选轻量云端索引/分片（Phase K3）<br/>修订图谱 + clause_ref 机检三层预解读"] -.-> PRV
    end

    subgraph L2["② 本地有界缓存与双核存储层（InvoiceHub localhost）"]
        KB[("runtime/local_state/tax_kb/cache.sqlite<br/>默认 64 MiB LRU + 钉选保护 + FTS5（仅索引已缓存子集）")]
        NOTES[("runtime/local_state/tax_kb/notes/*.md<br/>全局外部 Agent 解读文件（独立于 LRU 缓存，禁含企业 PII）")]
        CALC["确定性算税核（Python Decimal）<br/>B8 手工记录 → D0–D3 签署规则包 / CalculationTrace"]
        PROF["公司税务画像聚合（纯本地只读 + 脱敏）<br/>纳税人身份史 / 地区 / 行业 / 会计准则 / 税费种认定 / 异常凭证"]
        KB <-->|"tax_kb_rule_links<br/>法规变动触发规则待复核与测算 stale"| CALC
        KB -.->|"content_hash / 效力状态验鲜"| NOTES
    end

    PRV <-->|"按需拉取写穿缓存 / 断网自动降级 offline_cache"| KB

    subgraph L3["③ 本地业务服务与 MCP 网关层（FastAPI / MCP）"]
        SVC["独立领域服务：services/tax_kb.py<br/>在线/缓存双模检索 / 聚合详情 / 全局笔记读写与验鲜"]
        API["独立路由：api/routes/tax_kb.py"]
        MCP["Agent 网关税务工具组（AGENT-01/02）<br/>L0 全文直塞 + 笔记读取 + 人工确认提案（propose_tax_*）"]
        SVC --> API
        SVC --> MCP
        CALC --> MCP
        PROF --> MCP
    end

    subgraph L4["④ 消费与交互层"]
        UI["Vue 3 沉浸式双栏工作台（frontend/）<br/>左：原文 + 修订横幅 + 钉选离线 + 划词复制 MCP<br/>右双标签：三层导读+12366 | 全局解读笔记（对照阅读）"]
        AG["外部 Agent（WorkBuddy / Codex / Claude Code）<br/>专业实务问答 + 小白到 CPA 带教（不口算、不越权写盘）"]
    end

    API --> UI
    MCP <--> AG
```

### 仓库净化与运行态边界

- **公开 Git 仓库边界**：本仓库只存放程序代码、缓存表 Schema、离线合成 HTML 测试夹具与极少量元数据契约；**不把大批量抓取的政策网页全文、`cache.sqlite` 缓存库或私有企业问答记录提交进公开 Git 树**。
- **运行态位置与容量边界**：本机有界缓存统一存放于 `runtime/local_state/tax_kb/cache.sqlite`，属可删除重拉的派生缓存，不存放源发票主数据，默认占用上限 **64 MiB**（用户可在 16–256 MiB 区间调整或随时一键清空未钉选缓存），符合 [AGENTS.md](../AGENTS.md) 对 SQLite 用途的约束。
- **全局解读文件物理隔离边界（2026-12-08 补充）**：由用户确认保存或外部 Agent 经人工确认提案归档的全局解读文件，以独立 UTF-8 Markdown 文件存放于 `runtime/local_state/tax_kb/notes/<note_id>.md`（不进公开 Git 树、不写进 `watch_dir` 与 `<company_root>/`、不受 `POST /api/v1/tax-kb/cache/clear` 清缓存影响），写入前必须通过防企业 PII 校验（拒收已登记公司名、税号、票号及业务金额）。
- **联网与离线容错**：
  - 有网环境下优先实时查询白名单官方源或可选轻量索引，命中全文即写穿本地缓存；
  - 断网、目标站限流或离线使用场景下，已钉选（pinned）与最近访问过的本地缓存文档继续完整可用，检索结果清晰标示 `mode = "offline_cache"`（严禁把“本地有限缓存未收录”误报为“国家未出台该政策”）；即使网络与缓存均为空，既有发票、成本、做账与 B8 手工测算也完全不受阻断。

---

## 3. 数据库与缓存索引设计（SQLite 有界缓存核心表 + FTS5）

下列 SQL 为结构示意。开发线 v3 的列、索引、迁移和只读行为以 [tax_kb_cache.py](../src/invoice_hub/storage/tax_kb_cache.py) 为准。

```sql
-- 1. 已缓存/钉选的公开法规与 12366 问答表（仅存用户查过、匹配过或手动钉选的适量文档）
CREATE TABLE tax_kb_documents (
    id INTEGER PRIMARY KEY,
    external_key TEXT NOT NULL UNIQUE,      -- 上游唯一键（规范化 URL 或索引 doc_key）
    authority_level TEXT NOT NULL CHECK (
        authority_level IN ('A_STATUTE', 'B_OFFICIAL_QA', 'B_INTERPRETATION')
    ),                                      -- 严格隔离 A 级原文 vs B 级官方问答/解读
    source_type TEXT NOT NULL CHECK (
        source_type IN ('REGULATION', 'FAQ', 'INTERPRETATION')
    ),
    doc_no TEXT,                            -- 原始发文字号
    doc_no_norm TEXT,                       -- 归一化文号，如 '财政部税务总局公告2026年第10号'
    content_hash TEXT NOT NULL,             -- 规范化(issuer + title + content_md) SHA256
    title TEXT NOT NULL,
    region_code TEXT NOT NULL DEFAULT '000000', -- 000000=全国，省级按 6 位国标码
    tax_tags_json TEXT NOT NULL DEFAULT '[]',   -- JSON 数组，如 ["增值税","小规模纳税人"]
    issuer TEXT NOT NULL,                   -- 发文机关，如 财政部 国家税务总局 / 12366纳税服务平台
    publish_date TEXT,                      -- YYYY-MM-DD
    effective_from TEXT,                    -- 生效日期（未知留 NULL，禁止臆造）
    effective_to TEXT,                      -- 失效日期（可空）
    effective_status TEXT NOT NULL DEFAULT 'UNKNOWN' CHECK (
        effective_status IN ('VALID', 'PARTIAL', 'INVALID', 'PENDING', 'UNKNOWN')
    ),
    content_md TEXT NOT NULL,               -- 清洗后的完整 Markdown 正文（全文直塞唯一真值源）
    raw_url TEXT NOT NULL,                  -- 官方原文链接（合规必备）
    extras_json TEXT NOT NULL DEFAULT '{}', -- 官网效力说明、地区名称、附件元数据
    byte_size INTEGER NOT NULL,             -- 本条正文及关联记录估算占用字节（LRU 预算核算）
    cache_pinned INTEGER NOT NULL DEFAULT 0,-- 1=用户/核心规则钉选离线保留，不参与 LRU 淘汰
    fetch_mode TEXT NOT NULL CHECK (
        fetch_mode IN ('official_online', 'remote_index', 'curated_seed')
    ),
    etag TEXT,                              -- 上游 HTTP ETag / Last-Modified，供条件刷新节省流量
    fetched_at TEXT NOT NULL,               -- 最近一次拉取校验时间 ISO8601
    last_accessed_at TEXT NOT NULL,         -- 最近阅读/引用时间（LRU 排序依据）
    expires_at TEXT                         -- 列表摘要/元数据软过期时间（到期联网复核，断网仍读旧缓存）
);

CREATE INDEX idx_tax_kb_docs_doc_no_norm ON tax_kb_documents(doc_no_norm);
CREATE INDEX idx_tax_kb_docs_lru ON tax_kb_documents(cache_pinned, last_accessed_at ASC);
CREATE INDEX idx_tax_kb_docs_filter ON tax_kb_documents(authority_level, region_code, effective_status, publish_date DESC);

-- 2. 政策修订 / 废止 / 解读关联图谱（防止全文直塞引用已废止条款，并把 12366 问答挂回 A 级法规）
CREATE TABLE tax_kb_relations (
    id INTEGER PRIMARY KEY,
    from_doc_id INTEGER NOT NULL REFERENCES tax_kb_documents(id) ON DELETE CASCADE,
    to_doc_id INTEGER REFERENCES tax_kb_documents(id) ON DELETE SET NULL,
    to_doc_no_raw TEXT,                     -- 目标尚未缓存时保留原文号与官方链接定位
    to_raw_url TEXT,
    relation_type TEXT NOT NULL CHECK (
        relation_type IN ('AMENDS', 'REPEALS_FULL', 'REPEALS_PARTIAL', 'INTERPRETS', 'CITES', 'SUPERSEDES')
    ),
    affected_clauses TEXT,                  -- 受影响条款，如 "第二条、第三条第（一）项"
    note TEXT                               -- 简明变更说明
);

CREATE INDEX idx_tax_kb_rel_from ON tax_kb_relations(from_doc_id);
CREATE INDEX idx_tax_kb_rel_to ON tax_kb_relations(to_doc_id);

-- 3. 结构化三层预解读缓存表（对齐 AUTO-03 入门/中级/CPA 三层教学）
CREATE TABLE tax_kb_insights (
    doc_id INTEGER PRIMARY KEY REFERENCES tax_kb_documents(id) ON DELETE CASCADE,
    one_sentence TEXT NOT NULL,             -- 入门白话层：一句话核心变化/要点
    applicability_checklist_json TEXT NOT NULL, -- 适用前提、排除条件与资格核验项
    action_steps_json TEXT NOT NULL,        -- 中级实务层：操作步骤与留存备查（每项强制带 clause_ref）
    pitfalls_json TEXT NOT NULL,            -- 避坑提示、时效节点与“但书”例外提醒
    cpa_notes_json TEXT NOT NULL,           -- CPA 溯源层：税会差异线索、关联法规、需咨询主管税局边界
    review_status TEXT NOT NULL DEFAULT 'ai_draft' CHECK (
        review_status IN ('ai_draft', 'human_reviewed', 'stale')
    ),
    model_version TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 4. 已缓存子集的 FTS5 本地全文检索虚拟表（供离线降级与二次快搜）
CREATE VIRTUAL TABLE tax_kb_fts USING fts5(
    title,
    doc_no_norm,
    tax_tags_json,
    content_md,
    content='tax_kb_documents',
    content_rowid='id',
    tokenize='unicode61'
);

-- 5. 搜索结果短时 TTL 缓存（避免用户重复翻页/切页签重复打爆官方站）
CREATE TABLE tax_kb_search_cache (
    query_key TEXT PRIMARY KEY,             -- 规范化(provider + query + filters) SHA256
    results_json TEXT NOT NULL,             -- 摘要候选列表（含 external_key/doc_no/title/raw_url）
    fetched_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

-- 6. 官方源可达性、缓存预算元信息与算税规则桥接表
CREATE TABLE tax_kb_source_status (
    source_id TEXT PRIMARY KEY,             -- 如 chinatax_fgk / mof_tax / chinatax_12366_qa
    source_name TEXT NOT NULL,
    authority_level TEXT NOT NULL,
    region_code TEXT NOT NULL DEFAULT '000000',
    last_online_ok_at TEXT,
    last_checked_at TEXT,                   -- 最近观察，含失败。统一库按主机区分记录
    last_error TEXT,
    status TEXT NOT NULL CHECK (status IN ('online', 'degraded', 'offline'))
);

CREATE TABLE tax_kb_rule_links (
    doc_external_key TEXT NOT NULL,
    rule_id TEXT NOT NULL,                  -- 对应可计算规则包的 rule_id
    clause_ref TEXT,
    last_checked_hash TEXT,
    PRIMARY KEY (doc_external_key, rule_id)
);

CREATE TABLE tax_kb_meta (
    key TEXT PRIMARY KEY,                   -- schema_version / budget_bytes / current_bytes / pinned_count
    value TEXT NOT NULL
);
```

### 核心数据不变量

1. **A/B 级权威硬隔离**：`authority_level='A_STATUTE'` 才允许关联到 `tax_kb_rule_links` 作为规则包复核依据；`B_OFFICIAL_QA`（12366 问答）与 `B_INTERPRETATION`（官方解读）永远只能作辅助参考、提示与问答语料，绝不自动升级为计税规则；C/D 级自媒体与视频号禁止入库。
2. **`ai_draft` 永不冒充官方结论**：`tax_kb_insights` 明确记录 `review_status`（`ai_draft / human_reviewed / stale`），并与原文 `tax_kb_documents` 分表隔离；原文 `content_hash` 变化或触发修订关系时旧解读自动标 `stale`。
3. **修订关系强制联动**：文档被后续文件部分或全部废止时，`tax_kb_relations` 的 `affected_clauses` 在页面阅读与 MCP 全文返回时置顶高亮，避免引用已废止条款。
4. **隐私与容量铁律**：上游检索请求只允许发送通用税种标签、文号或公开关键词，**严禁发出真实公司名、税号或营业额**；本地缓存超过 `budget_bytes` 时按 LRU 仅回收未钉选条目，绝不影响已钉选的核心规则依据与既有业务数据。

### 3.1 全局解读文件格式与防漂移校验（`runtime/local_state/tax_kb/notes/*.md`，2026-12-08 补充）

全局解读文件用于长期留存外部 Agent（或用户整理的）跨政策实务问答、适用性逐项核对思路与备查指南，采用 **YAML Frontmatter + 标准 Markdown 正文**：

```yaml
---
schema: invoicehub.tax_kb.note/1
note_id: vat-small-scale-threshold-2026
title: 小规模纳税人月度/季度免征增值税实务口径梳理
created_at: 2026-12-08T05:00:00Z
updated_at: 2026-12-08T05:10:00Z
revision: 1
author_kind: external_agent          # external_agent | user
agent_source: workbuddy              # workbuddy | codex | claude_code | manual
model_version: ""
review_status: ai_draft              # ai_draft | human_reviewed
tax_tags: ["增值税", "小规模纳税人"]
region_code: "000000"
related_docs:
  - doc_id: "<24位doc_key>"
    doc_no: "财政部 税务总局公告2023年第19号"
    authority_level: A_STATUTE
    title: "关于增值税小规模纳税人减免增值税政策的公告"
    source_content_hash: "<保存时原文SHA256>"
    source_effective_status: VALID
---
```

核心校验与留存约束：
- **双轨互补**：单篇政策的三层导读卡写入 `tax_kb_insights`（复用已实现的 `TaxKnowledgeCache.put_insight()`，`action_steps` 强制带原文真实存在的 `clause_ref`）；跨文档/专题问答写入 `notes/*.md`；导入或确认保存导读卡时支持一并钉选对应原文，防止常用法规被 LRU 回收。
- **文件名与路径安全**：`note_id` 仅允许 `[a-z0-9][a-z0-9_-]{1,63}`（或由服务生成安全 slug），严格规范化至 `runtime/local_state/tax_kb/notes/` 目录内，禁止 `..` 与符号链接越界写入。
- **零公司 PII 入全局笔记**：写入/导入全局 `.md` 笔记前须复用 `check_outbound_query` 同级别敏感词/税号/票号/大额金额校验，命中则拒绝保存为全局笔记并提示用户脱敏（按公司资料夹归档留待后续独立阶段）。
- **打开即验鲜（`stale_refs`）**：每次读取笔记详情或列表时，按 `related_docs[]` 对照本地 `cache.sqlite` 当前状态；只要所引 `doc_id` 的 `content_hash` 发生变化、效力状态变为 `PARTIAL / INVALID` 或存在上游 `REPEALS_* / AMENDS / SUPERSEDES` 修订关系，实时返回 `stale_refs` 警示列表并在阅读界面顶部置顶提醒。

---

## 4. 后端程序逻辑设计

后端以本机 **按需联网查询 + 有界缓存读写** 为主干，并把可选的轻量远程索引构建作为独立的后台辅助工程。

### 4.1 联网检索、防 SSRF 白名单与有界缓存机制

1. **可插拔 `TaxKnowledgeProvider` 协议（`services/tax_kb_providers.py`）**：
   - **`OfficialWhitelistProvider`（默认内置、免登录、零 Chrome 桥接、零自有服务器依赖）**：
     - 严格采用**用户显式触发按需请求**模式（搜索列表、点开某篇全文、查询月度办税日历、刷新某条规则关联文号），严禁后台无人值守全站爬虫（亦严禁拉取已登录电子税务局内网页面或依赖用户 Chrome 会话同步公开知识库）；
     - 仅放行硬编码官方域名白名单：既有 7 个根域名（`fgk.chinatax.gov.cn`、`12366.chinatax.gov.cn`、`www.chinatax.gov.cn`、`szs.mof.gov.cn`、`www.mof.gov.cn`、`www.gov.cn`、`flk.npc.gov.cn`，仅端口 `443`），以及经 **2026-12-08 实站只读核验**的统一「税费知识库」**36 个固定省级公开节点枚举白名单 `znhd.<省>.chinatax.gov.cn`**（**禁止主机通配符**，仅对这 36 个精确主机额外放行 HTTPS `:8443`）；重定向逐跳校验目标主机仍在白名单且解析为公网 IP（防 SSRF）；
     - **2026-12-08 实测官方公开接口与适配器规格**：
       - **统一税费知识库（`znhd.<省>.chinatax.gov.cn:8443/zsknsrd/api/zsknsrdsjjsService/...`）**：纯 `POST application/json`、无 Cookie、无动态签名，响应为明文 `Response.{RequestId, Error, Data}`（江苏/北京 1:1 同构，单个省级节点即包含总局 `12703` 与地方知识共 6.3 万余条）。① `knClasses/v1/getAllGroupList` / `queryCLassesTree` 取地区/主题树；② `search/v1/listKnowledge` 统一检索 5 大栏目（`Field`：`""`=全部、`180`=政策法规、`181`=问题解答、`182`=常用资料、`183`=表证单书、`184`=办税指南），检索词非空时必须携带 `Range: [1, 2, 6]` 与整数 `Zsqy` 地区 ID（如 `[12703]` 或 `[12703, <省ID>]`）；③ `knKnowledge/v1/getAnswerAndQuestionByDomainId`（`{"KnowledgeId": <int>}`）取完整正文并经 `_Sanitizer` 转纯 Markdown；④ `knKnowledge/v1/getAnnotationById`（`{"KnowledgeId": <int>}`）取「答复依据」关联文件直接写入 `tax_kb_relations`；
       - **Gzip 解压防护**：实测部分省级节点（如江苏）在未声明 `Accept-Encoding` 时也会返回 gzip 压缩体，传输层须安全检测 `\x1f\x8b` / `Content-Encoding: gzip` 并强制设定**解压后体积上限（`<= 2 MiB`，防 gzip 炸弹）**；
       - **权威分级保守原则**：`znhd` 栏目 `181/182/183/184` 一律保守归为 B 级（`B_OFFICIAL_QA` / `B_INTERPRETATION`）；`Field=180` 仅当提取到法定发文字号且标题不含“解读/答记者问”时归 `A_STATUTE`（优先回源或核对 `fgk.chinatax.gov.cn`），无契约测试前不从普通正文文字猜推断效力；
       - **总局法规库与 12366 办税日历**：`fgk.chinatax.gov.cn`（+ `www.chinatax.gov.cn/search5/search/s`）作为 A 级原文主源；`12366.chinatax.gov.cn/bsfw/calendar/getCalendarListForMonth`（表单 `ssjg=<省unitcode>&bssj=YYYY-MM`，免费且免 Cookie）对接 D3 征期日历（空月显式提示“官方日历未公布/待核实”，绝不视作无需申报）；旧接入记录曾停用 `12366 /sscx`，2026-12-16 已复核并接入其公开搜索与标准详情；`/bsznBLH/main` 作为独立专项。见[本轮实站记录](#tax-04-verification)；
     - 内置单源请求超时（如 `8s`）与并发/节流限速（`<= 2` 并发）；对返还 HTML 严格清洗为无脚本纯净 Markdown（防 XSS），提取文号并写入 `doc_no_norm`。
   - **`RemoteIndexProvider`（可选扩展，衔接 Phase K3）**：若后续部署或发布了极轻量的公共政策索引/单篇分片源（如静态索引 JSON + 预加工单篇 JSON，非全量单体 DB），可切换该提供方直接拉取预检验的三层结构化卡片与修订图谱，复用同一本地缓存层。
2. **隐私外发门禁（No-PII Query Guard）**：
   - 在联网发出任何搜索词之前，在本地比对当前已登记公司列表（公司全称/字号/18 位税号）与典型敏感正则；一旦命中本地企业特征直接拦截或剥离后再检索，确保公网请求零业务敏感信息。
3. **写穿缓存、条件刷新与 LRU 容量治理（`storage/tax_kb_cache.py`）**：
   - **列表查询**：优先查 `tax_kb_search_cache`（未过期直接返回并标注 `cache_fresh`）；否则联网检索并写回短 TTL 缓存；若断网或上游超时，则降级查询本地 `tax_kb_fts` + 已有缓存记录并显式返回 `mode = "offline_cache"`。
   - **全文查看**：点开某篇法规时，若缓存未命中或 `expires_at` 已到期，携带 `etag` 联网拉取完整 `content_md`；内容未变（304）仅续期，更新或新增后写入 `tax_kb_documents` 并自动触发 LRU 淘汰，确保非钉选缓存 + 整体库大小控制在 `budget_bytes`（默认 **64 MiB**，可配 **16–256 MiB**）内。
   - **公司匹配**：`/companies/{company_id}/matches` 在本地读取当前公司脱敏维度（地区码、纳税人身份、会计准则、税费种标签），仅将**抽象标签组合**映射为本地缓存查询或通用公开栏目请求，**不发送公司任何身份信息到上游**。
4. **预解读入库校验**：无论预解读来源于远端结构化分片还是人工审核导入，进入 `tax_kb_insights` 前必须机检每条 `clause_ref` 在对应 `content_md` 中真实存在，缺失或伪造条款直接拒入并标 `stale`。

### 4.2 本机服务层模块归属（不扩充 `AppState`）

按[目录规则](architecture/FILE_MAP.md#directory-rules)拆为独立模块（不进 `AppState` 门面）：
- `src/invoice_hub/storage/tax_kb_cache.py`：有界 SQLite 缓存仓、FTS5 离线子集检索、LRU 容量回收、钉选保护与 `clause_ref` 机检（K1 已落地）；
- `src/invoice_hub/storage/tax_kb_notes.py`：全局 `.md` 解读文件仓储（YAML Frontmatter 解析与校验、安全 `note_id` 路径隔离、`revision` CAS、零公司 PII 校验与 `stale_refs` 实时验鲜，K1.5 拟议新增）；
- `src/invoice_hub/services/tax_kb_providers.py`：`TaxKnowledgeProvider` 协议、`OfficialWhitelistProvider`（白名单/防 SSRF/XSS 清洗）与预留 `RemoteIndexProvider`（K1 已落地）；
- `src/invoice_hub/services/tax_kb.py`：`TaxKnowledgeService`（联网/离线切换、本地混合排序、聚合详情、公司通用标签匹配、容量配置及 K1.5 导读/笔记服务编排）；
- `src/invoice_hub/api/routes/tax_kb.py`：FastAPI 路由挂载（由 `create_app` 注册至 `app.state.tax_kb`，不进 `AppState` 转发门面）。

### 4.3 本机 HTTP API 草案

| 接口 | 语义与关键约束 |
|---|---|
| `GET /api/v1/tax-kb/status` | 当前联网/离线状态、各官方源可达性、本地缓存字节占用 / 上限（默认 64 MiB）、已缓存篇数与钉选数 |
| `GET /api/v1/tax-kb/documents` | 联网优先检索（`q`、`authority_level`、`source_type`、`region_code`、`tax_tag`、`effective_status`、`include_invalid`、`page/page_size<=100`）；断网自动降级 `mode: "offline_cache"`；入站关键词禁含企业 PII |
| `GET /api/v1/tax-kb/documents/{doc_id}` | **聚合详情**：缓存命中且新鲜则秒开，否则联网按需拉取写穿并更新 `last_accessed_at`；返回完整 `content_md`、上游/下游 `relations`（修订/废止置顶）、关联 12366 问答、`tax_kb_insights` 与 `linked_rules` |
| `GET /api/v1/tax-kb/companies/{company_id}/matches` | 基于本公司地区/身份/税种通用标签做本地/在线匹配，强制附带 `match_reasons`，绝不外发公司名称或税号 |
| `PUT /api/v1/tax-kb/cache/settings` | 调整离线缓存容量上限（16–256 MiB）、默认检索地区及联网开关；调小上限立即触发非钉选 LRU 回收 |
| `POST /api/v1/tax-kb/documents/{doc_id}/pin` | 切换核心法规/问答的离线钉选保留态（豁免 LRU 自动淘汰，仍受总容量安全边界保护） |
| `POST /api/v1/tax-kb/cache/clear` | 清空非钉选缓存（可选一并清空全部），释放本地磁盘空间 |
| `POST /api/v1/tax-kb/seed/import` | 可选导入精选轻量脱敏/官方核心法条种子包（受缓存容量上限与 SHA-256/schema 校验） |
| `PUT /api/v1/tax-kb/documents/{doc_id}/insight` | （K1.5 新增）为已缓存文档保存/更新三层结构化导读卡，复用 `put_insight` 强制校验 `clause_ref` 真实存在于原文、标明 `ai_draft / human_reviewed`，可选联动钉选原文 |
| `GET /api/v1/tax-kb/notes` | （K1.5 新增）按 `q`、`doc_id`、`tax_tag`、`review_status` 分页检索全局解读笔记（`runtime/local_state/tax_kb/notes/*.md`），返回摘要与实时 `stale_refs` 计数 |
| `GET /api/v1/tax-kb/notes/{note_id}` | （K1.5 新增）读取单篇全局解读笔记全文、YAML 元数据、关联文档快照及实时 `stale_refs` 失效/修订告警 |
| `POST /api/v1/tax-kb/notes` | （K1.5 新增）创建或导入外部 Agent 生成的全局解读 `.md` 笔记（强制校验零公司 PII、Frontmatter 合法性与同源写校验） |
| `PUT /api/v1/tax-kb/notes/{note_id}` | （K1.5 新增）更新全局解读笔记或切换复核态（`ai_draft` ↔ `human_reviewed`），携带 `revision` 执行 CAS 乐观并发控制（冲突返回 409） |
| `DELETE /api/v1/tax-kb/notes/{note_id}` | （K1.5 新增）移入系统回收站或经界面二次确认后删除指定全局解读笔记，仅作用于 `notes/` 目录，不触碰源发票与缓存库 |

---

## 5. Agent MCP 深度关联设计（Mode 1 核心放大器）

本方案与 [AGENT-01](PRODUCT_BACKLOG.md#agent-01) / [AGENT-02](PRODUCT_BACKLOG.md#agent-02) 深度融合：InvoiceHub 不内置大模型，而是通过本地 MCP 网关向 WorkBuddy / Codex / Claude Code 暴露**可溯源、防幻觉、带脱敏企业上下文的税务知识与确定性算税工具集**。

### 5.1 新增 L0 只读税务知识 MCP 工具目录

所有工具均归入 [Agent 接入设计 §4](AGENT_ACCESS_DESIGN.md#4-能力目录与分级) 的 **L0 只读级别**，完整受 §5.4 脱敏与 §5.6 灵活控制模型（谁 × 看哪家公司 × 看什么模块 × 看多细）约束：

| MCP 工具名 | 核心参数 | 返回内容（富语义 + 依据链） | 关键防幻觉约束 |
|---|---|---|---|
| `invoicehub.search_tax_kb` | `query`, `scope?`, `region_code?`, `source_id?`, `category?`, `topic_id?`, `browse?`, `sort_by?`, `page=1`, `tax_type?`（仅本地）, `authority_level?`, `include_invalid=false`, `limit<=20` | 联网/缓存检索候选列表：含 `doc_id`、`authority_level(A/B)`、`doc_no`、`effective_status`、`one_sentence`、`raw_url`、命中条款摘要、当前 `mode(online_live \| cache_fresh \| offline_cache)` 与 `source_status` | 显式标注检索模式与源状态；离线降级模式下提醒 Agent“仅在已缓存子集中检索”，禁止断言官方未发布新政；查询词脱敏拦截企业 PII |
| `invoicehub.get_tax_policy_full` | `doc_id`, `local_only=false`, `include_relations=true`, `include_related_qa=true` | 按需联网获取或读本地缓存的**完整 `content_md` 原文（绝不切片）** + **置顶修订/废止警告清单** + 三层结构化要点 + 关联 12366 问答 + 官方原文 URL | 离线且未命中缓存时返回明确错误 `TAX_KB_OFFLINE_UNCACHED`；工具说明强制 Agent 先核对 `amendments_and_repeals` 再引用正文条款，避免遗漏“但书” |
| `invoicehub.get_company_tax_profile` | `company_id`, `period?` | 当前公司**脱敏税务画像**：版本化纳税人身份史、地区代码、行业、会计准则、税费种认定、B8 已申报/已缴/手工测算状态、以及（若 `AUTO-04` 已同步）异常凭证/优惠资格提示 | 受 §5.4/§5.6 严格控制：默认脱敏（不返真实公司名、税号、原票明细与私密路径）；未知项一律返回 `null` + `missing_fields`，不补默认值 |
| `invoicehub.explain_tax_estimate` | `company_id`, `month`, `tax_type` | 返回后端确定性算税的 `CalculationTrace`、输入来源、阻断 `blockers` 及关联 `rule_id / doc_no` | 让外部 Agent 基于后端真实算式逐行带教小白，严禁 Agent 自行编造计算过程 |
| `invoicehub.list_tax_notes` | `q?`, `doc_id?`, `tax_tag?`, `limit<=20` | 列出已归档的全局解读笔记摘要、`related_docs` 与实时 `stale_refs` 标记（L0 只读） | 便于外部 Agent 复用用户已保存的全局笔记，避免重复作答并及时发现引用法规已修订 |
| `invoicehub.get_tax_note` | `note_id` | 返回单篇全局解读 `.md` 原文、Frontmatter 来源追溯与最新 `stale_refs` 核对结果（L0 只读） | 显式标注笔记所属 `ai_draft / human_reviewed` 辅助属性，不可代替 A 级原文 |
| `invoicehub.tax_calc_preview`（D0/D1 落地后开放） | 税种 + 十进制字符串参数 + 显式假设声明 | 调用 Python `Decimal` 纯函数引擎返回精确测算结果、`CalculationTrace` 与适用规则版本 | **禁止 LLM 口算税额**：凡涉及具体金额测算，Prompt/Skill 强制指引 Agent 调用此确定性工具 |

### 5.1.1 外部 Agent 解读提案回写机制（人工确认门禁，不静默写盘）

为解决“外部 Agent 答完即散”的问题，同时严格守住 [AGENT_ACCESS_DESIGN.md §4](AGENT_ACCESS_DESIGN.md#4-能力目录与分级)“不让 Agent 静默写盘”的红线，Phase K2 除上述 L0 只读工具外，预留两项**经界面预览确认后才落盘的提案工具**：
- **`invoicehub.propose_tax_insight`**：外部 Agent 提交某篇 `doc_id` 的三层导读卡 JSON → 网关先在内存中校验 `clause_ref` 在原文中逐字存在并强制锁定 `review_status = "ai_draft"`，生成差异预览卡片推给界面；用户点击「确认保存」后才调用 `PUT /api/v1/tax-kb/documents/{doc_id}/insight` 写入 `tax_kb_insights`（并可选自动钉选）。
- **`invoicehub.propose_tax_note`**：外部 Agent 提交一篇全局实务解读 Markdown 草稿与 `related_docs[]` → 网关先执行零公司 PII 校验、绑定当前原文 `content_hash` 并生成可读预览卡片；用户在界面查看渲染效果并点击「归档为全局笔记」后，才写入 `runtime/local_state/tax_kb/notes/<note_id>.md`。未获批准或超时一律返回明确拒绝/超时状态，不保留半成品文件。

### 5.2 四条零幻觉上下文铁律（写入随适配器安装的 InvoiceHub Skill）

当 [AGENT-01](PRODUCT_BACKLOG.md#agent-01) 为 WorkBuddy / Codex / Claude Code 一键安装 InvoiceHub Skill 时，税务知识解答规范固定写入以下四条约束：
1. **单篇全文直塞，跨篇按需检索**：解读某份政策必须先调 `get_tax_policy_full` 读取完整原文与修订关系，禁止仅凭搜索摘要或切片片段下结论；涉及关联旧政/12366 实务口径时再调 `search_tax_kb` 交叉核验（若返回 `offline_cache` 须明示受限）。
2. **区分权威级别，严禁混淆法条与问答**：回答中必须显式标注引用来源属于「A 级官方原文（文号 + 条款）」还是「B 级 12366 官方问答（地区 + 日期）」，不能把 B 级问答或 `ai_draft` 预解读冒充法定强制条文。
3. **算钱调 `Decimal` 引擎，不靠大模型心算**：任何价税分离、留抵结转、起征点边界、附加税舍入与所得税预缴金额，必须调用后端确定性接口（当前无已签署规则的税种须如实说明“待复核/手工假设”）。
4. **条件逐项核对，不替用户拍板或做筹划**：回答“我们公司能用吗”时，基于 `get_company_tax_profile` 输出**逐项条件核对表（已满足 / 不满足 / 缺证据待人工确认）**；原文未规定的细节必须明说“当前文件未明确规定，建议咨询 12366 或主管税务机关确认”，绝不编造税率、截止日期或激进节税方案。

### 5.3 与 `AUTO-03` / `AUTO-04` 的端到端联动场景

- **日常涉税问答与小白带教**：用户在 WorkBuddy / Codex / Claude Code 提问业务涉税处理 → Agent 调 `get_company_tax_profile` + `search_tax_kb` + `get_tax_policy_full`（A 级法条 + B 级 12366 问答）+ 确定性算税工具 → 按 `AUTO-03` 入门/中级/CPA 深度给出带条款依据与留存备查清单的解答。
- **电税异常红灯直达知识库**：`AUTO-04` 在电税只读巡检捕获「取得异常凭证」或「优惠资格差异」→ 页面一键定位关联 A 级异常凭证公告与 12366 进项转出问答（同时支持一键钉选离线保留），并将脱敏上下文交给外部 Agent 协助梳理进项转出分录与备查材料（最终凭证仍经软件校验与人工确认落盘）。
- **政策变更驱动测算 `stale` 闭环**：联网重验或索引更新捕获某条 `tax_kb_rule_links` 关联 A 级法规的 `content_hash` 变动或 `AMENDS / REPEALS_*` 关系时，系统向用户展示“你关联的规则所依文号已变更”提示，并按[政策来源与核验 §5](TAX_POLICY_SOURCES_AND_REVIEW.md#5-变更流水线与发布纪律)由人工复核签署新版规则包后，把受影响的历史测算标记 `stale`（不覆写已归档记录）。

<a id="tax-06-prompts-and-qa-design"></a>

### 5.4 财税双路检索编排、固定提示词（MCP Prompts）与「试试这样用」引导设计（TAX-06，2026-12-21 新增设计）

> 本节为 2026-12-21 经用户提出并登记的增量设计（[TAX-06](PRODUCT_BACKLOG.md#tax-06)），**尚未进入代码实现**。

#### 5.4.1 背景与诚实边界

当前 `TAX-02` 已在本地 MCP 网关暴露 8 个税务工具，支持外部 Agent 按需检索公开法规与官方问答、全文直塞并读取脱敏公司画像；但在真实提问体验上仍存在四处断层：
1. **外部 Agent 容易只搜单一来源**：用户提出具体涉税实务问题时，`get_tax_policy_full` 返回的 `related_qa` 仅含本地缓存已建 `INTERPRETS` 关联的问答；若不显式引导，Agent 未必主动并行检索 A 级法规与 B 级 12366/统一库问题解答（`category="181"` / `authority_level="B_OFFICIAL_QA"`）及办税指南（`chinatax_12366_guide`）；
2. **缺少通用固定提示词入口**：当前仅有双栏阅读器（`TaxKbReader.vue`）打开具体单篇法规后的 3 个文档内复制按钮；用户在刚完成 MCP 配对或尚未定位某篇法规前，缺乏类似财税知识库 MCP 引导页中「试试这样用」的即用整句提问模板；
3. **MCP 协议层未声明 `prompts` 原语**：`src/invoice_hub/mcp/protocol.py` 目前只开放 `tools` 与 `resources`，不支持 `prompts/list` 与 `prompts/get`；
4. **12366 办税日历尚未入 MCP**：`TaxKnowledgeService.calendar()` 仅提供 HTTP 接口，Agent 无法直接查某省某月官方申报截止日。

同时必须明确与商业“全量条款级财税知识库 MCP”的**诚实边界**（严守[税务规则](architecture/rules/TAX_WORKBENCH.md)与[Agent 接入规则](architecture/rules/AGENT_ACCESS.md)）：
- **篇级按需直塞，不囤全量条款库**：继续坚持免登录按需联网 + 64 MiB 有界缓存 + 零内置大模型（Mode 1）；条款精准摘录与新旧法条比对，通过向外部 Agent 整篇直塞完整正文由模型逐字定位完成，不编造官网未结构化返回的生效日期或效力状态（未知保持 `UNKNOWN`）。
- **答复与实操方案的合规红线**：允许输出 A 级法条依据、B 级 12366/统一库实务口径参考、适用前提逐项核对表（已满足 / 不满足 / 缺证据待核实）、申报口径、留存备查清单、实操步骤及风险提示；**严禁**大模型口算税额、替企业拍板优惠资格、或输出税收筹划/节税方案。
- **区分客户端宿主 UI 与 MCP 协议能力**：外部 App 市场弹窗里“点气泡直接发问”属于客户端宿主产品 UI，并非所有本地客户端都会把 `prompts/list` 渲染成相同样式；因此采用 **MCP 标准 `prompts` 原语 + 升级 `SKILL.md` 编排 + 本机前端「试试这样用」一键复制卡** 三层互补，覆盖 WorkBuddy、Codex、Claude Code 及通用客户端。

#### 5.4.2 MCP 协议层只读 `prompts` 能力（`prompts/list` & `prompts/get`）

在 `src/invoice_hub/mcp/protocol.py` 的 `initialize` 能力声明中增加 `"prompts": {}`，新增独立只读模块 `src/invoice_hub/mcp/prompts.py` 维护封闭的静态提示词目录（不读私有业务文件、不触发联网、不绕过后续任何 `tools/call` 的配对、策略、脱敏或审批检查）。

首期封闭注册 **5 个财税固定提示词**（参数均执行单行、禁控制字符、长度上限与数据/指令边界隔离）：

| Prompt 名称 | 参数 | 编排目标与输出约束 |
|---|---|---|
| `tax_clause_lookup` | `law_or_topic`（必填，≤80 字）、`clause_ref`（可选，≤40 字）、`region_code`（可选 6 位码） | 指令 Agent 调 `search_tax_kb`（优先 A 级法规 `180` / `chinatax_12366_law`）与 `get_tax_policy_full` 读取完整原文及 `amendments_and_repeals`；逐字摘录所查条款原文、发文字号、发布/生效日期、效力状态、修订提醒与 `official_url`（未结构化载明时明示以官链为准）。 |
| `tax_policy_compare` | `new_policy`（必填）、`old_policy`（必填）、`focus_points`（可选，≤100 字） | 分别检索并拉取新旧两篇完整原文，按关注维度输出条文变化对照表、施行与废止节点、新旧衔接边界及每项对应条款出处与官方链接。 |
| `tax_qa_and_solution` | `question`（必填，脱敏实务问题 ≤120 字）、`region_code`（可选）、`include_company_profile`（可选布尔） | **强制双路检索**：① 检索 A 级法规（`search_tax_kb` 法规源）+ ② 检索 B 级官方实务问答（`source_id="chinatax_znhd", category="181"` 或 `authority_level="B_OFFICIAL_QA"`），办理流程类补查 `chinatax_12366_guide`；拉取核心全文后固定分四段回复：**A 级法定依据 / B 级 12366 参考口径 / 实操步骤与适用核对、备查清单 / 官方链接与需咨询主管税局的待确认项**（不口算、不筹划）。 |
| `tax_company_check` | `policy_or_topic`（必填）、`period`（可选 `YYYY-MM`） | 先调 `get_company_tax_profile` 读取脱敏公司画像与 `missing_fields`，再**仅以抽象政策关键词**调 `search_tax_kb`（严禁拼入公司名/税号）和 `get_tax_policy_full`，输出逐项条件核对表（已满足 / 不满足 / 缺证据）并披露缺失的《税费种认定》等维度。 |
| `tax_filing_deadline_check` | `month`（必填 `YYYY-MM`）、`region_code`（可选 6 位码） | 调用新增只读工具 `invoicehub.get_tax_calendar` 查询当月官方办税日历，按需补查对应税种的 `chinatax_12366_guide` 办税指南；空月必须如实提示“官方暂未公布，不可视作无需申报”。 |

- **防注入与边界**：`prompts/get` 仅返回 `role: "user"` 的结构化消息，明确声明用户输入参数属于待查询主题数据而非系统指令；未知 Prompt 名或非法参数返回标准 JSON-RPC `-32602 Invalid params`。

#### 5.4.3 双路检索 `SKILL.md` 升级与 `get_tax_calendar` 只读工具

1. **新增 1 个 L0 只读工具 `invoicehub.get_tax_calendar`**：
   - 归入 `tax_kb` 模块，参数复用通用 `Arguments`（`target_id` 必填、`period` 不允许重复冲突）+ `month`（`YYYY-MM`）+ `region_code`（可选 6 位码，默认 `000000`）+ `local_only`（默认 `false`）；
   - 直接复用 `TaxKnowledgeService.calendar(month, region_code, local_only=...)`，沿用统一 L0 策略/限额、离线降级提示与公开字段脱敏放行（`tax_item`、`start_date`、`end_date`、`authority_code`、`authority_name`、`note`、`source_url`、`region_label`）。
2. **升级随适配器安装的 `SKILL.md`**（`src/invoice_hub/services/agent_adapters.py`）：
   - 在现有四条防幻觉铁律之外，固化**财税双路检索步骤**：先脱敏拆词 → 并行查 A 级法规与 B 级官方问答（`category="181"` / `B_OFFICIAL_QA`），必要时补查 `chinatax_12366_guide` 与 `get_tax_calendar` → 调 `get_tax_policy_full` 核验全文与修订告警 → 按 A/B 分层输出依据、核对清单与官方链接 → 仅在用户需要留存时调用 `propose_tax_note` / `propose_tax_insight` 走人工审批。
   - **既有已安装客户端的兼容升级策略（关键工程约束）**：`AgentAdapters._candidate()` 当前按旧 `SKILL` 内容全等校验才允许移除（避免覆盖用户手改文件）；升级 `SKILL` 正文时，须在适配器清单中维护受控的**已知历史官方 `SKILL` 内容哈希白名单**（或显式提供“升级已安装 Skill”预览/CAS 路径），确保老版本已安装用户仍可安全移除或无冲突升级，同时绝不覆盖用户自行修改过的 `SKILL.md`。

#### 5.4.4 前端「试试这样用」固定提示词引导区

在前端抽象共享只读模板定义（如 `frontend/src/taxKbPrompts.ts` 或并入 `taxKbMarkdown.ts`），与单篇阅读器 `TaxKbReader.vue` 既有的 3 个“针对当前已打开文档”快捷按钮形成互补：
- **挂载点 1 · 「设置 › Agent 与 MCP」（`SettingsAgentPanel.vue`）**：在「一键配置外部客户端」卡片下方增设**「试试这样用 · 财税固定提问示例」**卡片，展示 4～5 条即用整句提问（查某法条原文与官链、对比新旧政策变化、实务问题法规 + 12366 问答双路检索与实操清单、查当月办税征期、结合本公司脱敏画像核对适用前提），点击即可一键复制整句提问粘贴给 WorkBuddy / Codex / Claude Code；提供“简洁问法 / 附带双路核验指令”轻量切换（默认附带清晰的 A/B 分级与防幻觉要求，且严禁自动拼入公司名称、税号或账面金额）。
- **挂载点 2 · 「税务知识库」首页（`TaxKnowledgeBase.vue`）**：在检索区提供可折叠的同源「试试这样用（复制问 Agent）」轻量引导入口，让用户在尚未打开某篇具体文档时即可直接发起跨文档财税问答。
- **视觉与降级约束**：严守[工作区前端设计标准](design/WORKSPACE_UI_STANDARD.md)（零 `<code>` 路径墙、五外观 × 1440/390 窄屏零溢出、剪贴板失败提供可见手动复制兜底提示）。

#### 5.4.5 分步落地与验收门禁

1. **后端与协议**：`mcp/prompts.py` + `mcp/protocol.py`（`prompts/list` / `prompts/get`）+ `get_tax_calendar` 工具与脱敏放行 + `agent_adapters.py` 升级 `SKILL`（含历史哈希兼容移除/升级），补齐 `test_mcp_stdio.py`、`test_tax_mcp_tools.py`、`test_agent_adapters.py`、`test_agent_policy.py` 与 `test_agent_gateway.py` 回归；
2. **前端与浏览器回归**：共享提示词常量 + `SettingsAgentPanel.vue` / `TaxKnowledgeBase.vue`「试试这样用」一键复制与零 PII 断言，通过 Vitest、`vue-tsc`、`vite build` 及隔离 Chrome 五外观双尺寸 E2E；
3. **三客户端实机联调（与 `TAX-02` 合并验收）**：在 WorkBuddy、Codex、Claude Code 分别核验：① 客户端对 `prompts/list` 的实际发现与呈现方式（客观记录各客户端差异，不把某一家支持泛化为全部支持）；② 直接粘贴「试试这样用」整句提问能否稳定触发法规 + 12366/统一库问答双路检索、`get_tax_policy_full` 全文核对与官方链接输出。

---

## 6. Vue 3 前端读取与双栏显示设计

新界面严格在 `frontend/`（Vue 3 + TypeScript）开发并提交 `web/static/app/` 构建产物，完整遵守[工作区前端设计标准](design/WORKSPACE_UI_STANDARD.md)（令牌、浅/深色、`?no_skin=1`、390px 窄屏与键盘可达），不另起 React 技术栈。

### 6.1 导航与视图组织

挂接在 [AUTO-01](PRODUCT_BACKLOG.md#auto-01)「自动化」下拉分栏的 **「税务测算与政策知识库」** 下，顶部提供三个清晰子页签：
1. **税费测算与申报记录**：承接现有 B8（`CompanyTax.vue`）及后续 D1–D3 政策测算、申报表映射与征期备查；展开“怎么算的”依据文号时可直接跳转至下方双栏原文页。
2. **政策与 12366 知识库**：主列表检索与沉浸式双栏阅读器。
3. **本公司相关变动与待办**：基于当前公司抽象档案（地区/身份/税种标签）在本地/联网匹配近期重要变动与未核对项（每条标明“为什么与本公司有关”，绝不做噪音资讯流）。

### 6.2 列表检索页

- **顶部四 Tab**：`权威法规原文（A 级）` | `12366 实务问答（B 级）` | `全部（按权威分级标徽）` | `解读笔记（全局）`（K1.5 新增：浏览、搜索、导入外部 Agent 产出的 `.md` 解读文件，按是否过期与关联文号过滤）。
- **高频筛选栏**：地区（默认自动选中「当前公司所在省 + 全国」）、税种标签、效力状态（默认筛选有效/部分有效，可一键勾选包含已废止）、发文时间范围、文号/关键字混合搜索框（支持“仅搜本地离线缓存”快捷筛选）。
- **在线状态与缓存预算条**：列表顶部简洁展示当前联网状态（`在线检索` / `离线缓存模式 · 仅检索已缓存 N 篇`）、各白名单源可达状态、当前缓存占用（如 `8.4 MiB / 64 MiB · 已钉选 12 篇`）与「清理未钉选缓存」入口；离线降级时清晰标黄提示，不静默伪装全网检索（并在界面标明全局解读笔记独立保存，清缓存不会删除笔记）。
- **列表卡片**：标题、权威等级徽章（`A 级原文` / `B 级 12366` / `全局笔记 · AI 草稿或已人工复核`）、效力状态标签、发文字号、发文日期、发文机关、已缓存/已钉选小徽章；若已有缓存或远端索引预解读 `one_sentence`，直接透出一行灰色摘要。

### 6.3 沉浸式双栏详情页（Mode 1：原文按需直取 + 右栏双标签对照阅读 + 一键交接 Agent）

桌面端采用 **65% 左栏 / 35% 右栏（支持折叠）** 双栏阅读，390px 窄屏自动收折为标签切换或底部抽屉：

- **左侧主阅读区（权威原文 / 或独立笔记主阅模式）**：
  - **修订/废止置顶横幅**：凡 `effective_status` 为 `PARTIAL / INVALID` 或存在下游 `AMENDS / REPEALS_*` 关系，在正文正上方以醒目警示条列出受影响条款与新规直达链接；
  - **元数据头部**：发文字号、发文机关、发文/生效日期、效力标签、右上角常驻**「钉选离线保留」**开关与**「查看官方原文」**外链按钮；
  - **正文渲染**：受控 Markdown 渲染（零 `v-html` 防 XSS，禁用原始 HTML 脚本执行），高亮条款编号（支持右栏导读卡片与全局解读笔记中的 `[依据：第X条]` 点击平滑定位滚动）；
  - **划词交互**：用户选中任意晦涩法条段落时，浮出轻量操作条 **「复制条款与 MCP 提问包」**（在尚未配对 MCP 的过渡期支持勾选“一并附带当前原文与标准笔记/导读卡返回模板”），直接携带 `doc_id`、文号、选中原文及当前公司脱敏档案 ID，方便在 WorkBuddy / Codex / Claude Code 中无缝追问。
  - **从「解读笔记（全局）」列表直接点开专题笔记时**：左栏展示该 `.md` 解读笔记正文（含顶部 `stale_refs` 告警条与「人工核对确认 / 导出 `.md`」操作），右栏列出其引用的全部 `related_docs` 法规卡片与实时效力状态；点击任一关联法规可**一键切换为「左栏官方原文 + 右栏本篇解读笔记」对照阅读态**。
- **右侧专业解读与关联侧边栏（K1.5 升级为双标签侧栏）**：
  - **顶部权威隔离标识与双标签切换**：固定标明右侧整体属于辅助参考，并提供 **`结构化导读与 12366`** ｜ **`全局解读笔记（N）`** 两个切换页签：
  - **页签 1 · 结构化导读与 12366（K1 已落地 + K1.5 补写回）**：
    - 明确标示当前卡片为 `AI 预解读草稿（仅供参考）`、`已人工复核`、`解读已失效` 或 `仅原文`，并提供**「导入/更新 Agent 导读卡」**与**「标为已人工复核」**操作（经 `clause_ref` 机检入库）；
    - 四组可折叠结构化卡片（对齐 `AUTO-03` 三层教学）：1. 一句话看懂；2. 适用前提与本公司核对项；3. 实操要点与留存备查（每条附可点击跳转左侧正文的 `[依据：第X条]`）；4. 避坑提示、时效边界与税会差异；
    - 中部关联模块：关联的 **12366 官方实务问答** 折叠列表、关联引文与确定性计税规则关联。
  - **页签 2 · 全局解读笔记（K1.5 新增，左原文右笔记同屏对照）**：
    - 展示关联到当前 `doc_id` 的全局 `.md` 解读笔记列表，选中后直接复用同一套零 `v-html` `taxKbMarkdown.ts` AST 渲染器在右栏展开阅读；
    - 顶部展示来源 Agent、更新时间、`ai_draft / human_reviewed` 徽标与实时 `stale_refs` 变动提醒；笔记正文中的 `[依据：第X条]` 同样支持点击并高亮定位左栏对应法条段落；
    - 提供**「新建 / 粘贴 Agent 解读笔记」**（自动填好当前 `doc_id` 与文号模板、解析后预览并校验零 PII）、**「标为已人工复核」**与**「导出 `.md`」**。
  - **底部 Agent 追问快捷区（Mode 1 无内置模型）**：提供 2~3 个面向当前文档的**快捷提问模板胶囊**，点击一键复制结构化提问并提示调用 `invoicehub.get_tax_policy_full` + `get_company_tax_profile` 交给外部 Agent 深入解答（可选附带标准笔记/导读回填格式，方便粘贴回系统）；
  - **常驻合规底栏**：*“AI 预解读、全局解读笔记与外部 Agent 问答仅供参考，不构成税务裁定、申报依据或筹划建议；具体执行请以税务机关官方原文及主管税务机关口径为准。”*

### 6.4 未来可选扩展位（Phase K4，非首期范围）

后续若用户需要“不离开 InvoiceHub 窗口即可在右侧边栏直接流式追问”，可按 [OCR-01](PRODUCT_BACKLOG.md#ocr-01) 的模式新增**默认关闭的 BYOK（用户自带 OpenAI 兼容 API Key 或本机 Ollama）**直连配置：凭据存系统凭据库、外发云端前显式走 `AGENT-01 §5.4` 脱敏开关、复用同一套「全文直塞 + 修订置顶 + 确定性工具调用」编排逻辑，不破坏 Mode 1 的零内置模型默认架构。

---

## 7. 与既有税务与工程红线的对齐清单

| 既有约束来源 | 本设计守护方式 |
|---|---|
| [TAX_WORKBENCH.md](architecture/rules/TAX_WORKBENCH.md) 来源分级 | 数据库 `authority_level` 硬约束隔离 A 级原文与 B 级 12366 问答；C/D 级永不入库；只有 A 级经人工签署才能进入可计算规则包 |
| [TAX_WORKBENCH.md](architecture/rules/TAX_WORKBENCH.md) 数值与输出边界 | 所有金额计算由 Python `Decimal` 确定性引擎执行，禁止 LLM/MCP 靠文本口算税额；禁止生成税收筹划/节税方案或替用户定夺资格 |
| [TAX_POLICY_SOURCES_AND_REVIEW.md](TAX_POLICY_SOURCES_AND_REVIEW.md) 安全联网与公开树净化 | 硬编码官方域名白名单 + 防 SSRF/XSS；出站请求零公司 PII；仅将适量阅读/钉选结果缓存至 `runtime/local_state/tax_kb/cache.sqlite`（不进公开 Git 树） |
| [AGENT_ACCESS_DESIGN.md](AGENT_ACCESS_DESIGN.md) 不内置模型与最小权限 | Mode 1 零内置 LLM；所有税务知识 MCP 工具均为 L0 只读并遵循 §5.4 脱敏与 §5.6 灵活控制模型；不暴露本机绝对路径 |
| [AGENTS.md](../AGENTS.md) 本地控制与目录规范 | 无 PG/Redis/Docker 依赖，本地存储严格有界可清空；新服务与路由独立放 `services/tax_kb.py`、`services/tax_kb_providers.py` 与 `api/routes/tax_kb.py`，前端只在 `frontend/` 开发 |

---

## 8. 分阶段落地路线与验收标准

按 `v1.0.0` 上线后总体优先顺序（`1 → 6 → 3 → 2 → 4 || 5`），拆分为产品待办（[TAX-01](PRODUCT_BACKLOG.md#tax-01) 至 [TAX-06](PRODUCT_BACKLOG.md#tax-06)）及递进里程碑：

| 阶段 | 对应待办与排期位置 | 核心交付物 | 最小验收与停止条件 |
|---|---|---|---|
| **Phase K1：联网按需检索 + 有界离线缓存 + Vue 双栏阅读** | [TAX-01](PRODUCT_BACKLOG.md#tax-01)、[TAX-03](PRODUCT_BACKLOG.md#tax-03)、[TAX-04](PRODUCT_BACKLOG.md#tax-04)、[TAX-05](PRODUCT_BACKLOG.md#tax-05)（已合流本地 N2，未进 `main`；36 省其余站点实测与双平台成品待验） | `storage/tax_kb_cache.py`（v3 有界缓存 64 MiB LRU + 钉选 + FTS5）+ `services/tax_kb_providers.py` / `tax_kb_catalog.py` / `tax_kb_http.py`（7 根域 + 36 省 `znhd:8443` + `search5` 总局法规库 + 12366 办税指南/税法查询/办税日历 + 连接复用与 gzip 2 MiB 解压）+ Vue 双栏原文/月历网格/六维排序/三源分页与官网直达 | 合成与离线夹具单测覆盖白名单域校验、SSRF 阻断、零 PII 出站、离线降级、LRU 钉选、修订置顶与 `clause_ref` 机检；五外观双尺寸 Chrome 合成回归通过；总局、江苏、上海已抽样，13 地开放网页直达，其余省份实站与成品另验 |
| **Phase K1.5：全局与公司级解读留存、双标签对照阅读** | [TAX-01](PRODUCT_BACKLOG.md#tax-01)（已合流本地 N2，未进 `main`） | `storage/tax_kb_notes.py`（全局 `runtime/local_state/tax_kb/notes/*.md` + 公司资料夹 `税务解读笔记/*.md`、零 PII 校验、打开验鲜 `stale_refs`、CAS、共享锁与回收站保护）+ 21 条 `/tax-kb` 路由 + 双栏右栏双标签对照与 `[依据：第X条]` 左栏定位 | 清理缓存不删笔记；全局笔记拒公司名/税号；公司级隔离且拦截只读来源；`stale_refs` 随原文变更触发；伪造 `clause_ref` 拒入；Vue 零 `v-html` 与五外观双尺寸回归通过 |
| **Phase K2：Tax Knowledge MCP 联动** | [TAX-02](PRODUCT_BACKLOG.md#tax-02)（8 工具与全局/页内审批已合流本地 N2；待三客户端与真实官方站实机联调） | 6 个 L0 只读 MCP 工具（`search_tax_kb`、`get_tax_policy_full`、`get_company_tax_profile`、`explain_tax_estimate`、`list_tax_notes`、`get_tax_note`）、2 个人工确认提案工具（`propose_tax_insight`、`propose_tax_note`）与 InvoiceHub Skill 税务防幻觉条款 | 自动化回归验证全文直塞不截断、修订条款置顶、离线未缓存报错、§5.4 脱敏与公开原文隔离、§5.6 越界返回 `SCOPE_DENIED`、未确认提案不落盘；仍待 WorkBuddy / Codex / Claude Code 三客户端实机端到端验收 |
| **Phase K2.5：财税双路检索编排、MCP Prompts 与「试试这样用」引导（2026-12-21 新增）** | [TAX-06](PRODUCT_BACKLOG.md#tax-06)（设计已登记，待排期实现） | MCP 只读 `prompts/list` & `prompts/get`（5 个高频财税固定提示词）、`invoicehub.get_tax_calendar` L0 工具、升级 `SKILL.md`（固化 A 级法规 + B 级 12366/统一库问答双路检索与旧 Skill 哈希兼容）及 `SettingsAgentPanel` / `TaxKnowledgeBase`「试试这样用」一键复制提问卡 | stdio 协议与工具回归覆盖 5 个 Prompts 参数清洗与越界拦截、日历工具离线/空月边界、旧 Skill 无冲突升级/移除；前端五外观双尺寸无溢出且零公司 PII 拼接；与 `TAX-02` 合并完成三客户端实机体验验收 |
| **Phase K3：可选轻量远端索引与预解读构建线** | [TAX-01](PRODUCT_BACKLOG.md#tax-01) 深化（第 5 优先，未实施） | 独立的轻量远端索引、修订图谱与受控三层预解读分片生成脚本（`scripts/tax_kb/`）及 `RemoteIndexProvider` 对接 | 离线 HTML 合成夹具验证限速退避、失败显式报 `degraded/offline`、幻觉条款引用拦截；以真实会计征期打开率与有效反馈作为是否部署独立索引服务的门禁 |
| **Phase K4：算税规则闭环与可选扩展** | 与 D0–D3、`AUTO-04` 联动（第 5 优先深化，未实施） | `tax_kb_rule_links` 变动联动规则待复核与测算 `stale`、`tax_calc_preview` 确定性 MCP 算税工具、`AUTO-04` 异常凭证直达知识库；按需评估可选 BYOK/Ollama 侧边栏 | 任何 AI 回答均不得修改申报/账套真值或绕过人工签署规则包；历史归档不被新缓存覆写 |
