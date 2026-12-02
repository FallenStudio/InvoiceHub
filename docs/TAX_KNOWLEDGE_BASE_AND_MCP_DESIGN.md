# 税务工作台公开知识库、12366 业务问答与 Agent MCP 联动设计（未实现）

> 2026-12-01 · 本文为 `v1.0.0` 上线后税务工作台的最新架构演进提案，**不代表已实现产品能力**。现行能力以[实现状态](../IMPLEMENTATION_STATUS.md)、[税务规则](architecture/rules/TAX_WORKBENCH.md)与源码（`services/company_tax.py` B8 手工基础）为准；待办拆分见[未来工作总览 TAX-01 / TAX-02](PRODUCT_BACKLOG.md#tax-01)。
>
> 配套阅读：[税务工作台设计](TAX_WORKBENCH_DESIGN.md) · [算法与政策规格](TAX_ALGORITHMS_AND_POLICY.md) · [政策来源与核验](TAX_POLICY_SOURCES_AND_REVIEW.md) · [价值评估与就绪度](TAX_WORKBENCH_VALUE_AND_READINESS.md) · [Agent 接入设计](AGENT_ACCESS_DESIGN.md) · [自动化工作台与财税专业化设计](AUTOMATION_WORKFLOWS_AND_SPECIALIZATION_DESIGN.md)。

---

## 1. 背景、已确认决策与「双核」定位

### 1.1 为什么重构原政策中心与问答路径

此前在[价值评估与就绪度](TAX_WORKBENCH_VALUE_AND_READINESS.md)中已识别出中小企业财会人员最真实的涉税痛点：不是“加减乘除算得慢”，而是**政策多变不知何时变、查不到准确文号条款、官网原文晦涩难懂、网传解读满天飞分不清权威度**。原设计卡在两个现实瓶颈上：
1. 若纯靠持续人工撰写政策解读，运营成本极高，缺少固定复核人力时只能退化为空列表；
2. InvoiceHub 定位为本机离线软件且不内置大模型，若只放冷冰冰的法条链接，新手与一线会计仍难以把政策映射到本公司具体业务。

将**「公开权威法规库（A 级）+ 12366 公开业务问答（B 级）+ 预生成结构化三层要点 + 外部 Agent MCP 结合本公司脱敏画像」**整合起来，形成**「双核驱动」**的税务工作台：

- **确定性算税核（Deterministic Engine）**：继续由 Python `Decimal` 纯函数 + 人工复核签署的 A 级规则包承担（B8 手工基础 → D0–D3 完整引擎、申报表行次映射、征期日历、留存备查清单），保障每一分钱可复算、可审计。
- **公开知识库与专业问答核（Knowledge & Q&A Engine）**：以低成本离线只读知识包承载官方原文、12366 实务问答、修订/废止图谱与预生成三层结构化要点，并通过 **MCP L0 只读工具** 将完整法规原文、关联问答、本公司脱敏税务画像与确定性算税能力提供给外部 Agent（WorkBuddy / Codex / Claude Code），在不内置大模型、不自建服务器的前提下提供高专业度、低幻觉的实务知识解答与带教。

### 1.2 已确认架构决策（2026-12-01）

| 决策项 | 已确认选择 | 设计约束与演进预留 |
|---|---|---|
| **1. 知识库构建与分发模式** | **方案 A：中心化构建版本化只读 SQLite 知识包，客户端按需拉取、本地离线查询** | 无需自建常驻服务器或要求用户安装 PostgreSQL/Redis/Docker；公开政策由中心离线流水线单次低频加工（可由定时工作流构建并经静态 Release 资产分发），客户端校验 SHA-256 后只读挂载到 `runtime/local_state/tax_kb/`。Schema 保持与 PostgreSQL + `pgvector` 同构，未来具备服务器条件时可平滑扩展方案 B（公网公共知识 API + 本地缓存） |
| **2. AI 解读与实时问答模式** | **模式 1：静态三层预解读卡片（离线秒开） + 外部 Agent MCP 深度问答** | 遵守[Agent 接入设计 §2](AGENT_ACCESS_DESIGN.md#2-目标与非目标)“软件本身不内置大模型”边界，零额外模型 API 成本；用户阅读原文时秒看预生成三层要点，深度追问与跨文档分析直接由已配对的 WorkBuddy / Codex / Claude Code 经 MCP 承接。应用内 BYOK / 本地 Ollama 流式侧边栏仅作未来 Phase K4 可选扩展位，不纳入首期范围 |

---

## 2. 系统总体架构分层（Plan A 无服务器离线双核架构）

系统拆分为四个解耦层级，严格保证“公开采集不进客户端进程”、“AI 预加工不阻塞前端”、“离线断网不阻断使用”、“公开数据与公司私密数据物理隔离”：

```mermaid
flowchart TB
    subgraph L1["① 中心化低频加工层（离线/定时构建，不运行在用户本机）"]
        A["A 级官方原文源<br/>总局法规库 / 财政部 / 法律法规库"] --> C["低频合规游标翻页采集<br/>HTML 清洗 Markdown + 文号归一 + 修订图谱"]
        B["B 级官方问答源<br/>12366 税费知识库 / 官方解读栏目"] --> C
        C --> P["异步预处理（JSON Mode 三层预解读 + 条款引用机检 + 切片）"]
        P --> R["静态构建与签名产物<br/>tax_kb_vN.sqlite + manifest.json + .sha256"]
    end

    subgraph L2["② 本地只读知识与双核存储层（InvoiceHub localhost）"]
        KB[("runtime/local_state/tax_kb/tax_kb.sqlite<br/>只读 SQLite：主表 / 修订图谱 / 三层预解读 / FTS5 / 覆盖声明")]
        CALC["确定性算税核（Python Decimal）<br/>B8 手工记录 → D0–D3 签署规则包 / CalculationTrace"]
        PROF["公司税务画像聚合（只读 + 脱敏）<br/>纳税人身份史 / 地区 / 行业 / 会计准则 / 税费种认定 / 异常凭证"]
        KB <-->|"tax_kb_rule_links<br/>法规变动触发规则待复核与测算 stale"| CALC
    end

    R -.->|"用户按需拉取 + SHA256 校验原子切换（断网不阻断）"| KB

    subgraph L3["③ 本地业务服务与 MCP 网关层（FastAPI / MCP）"]
        SVC["独立领域服务：services/tax_kb.py<br/>Hybrid Search / 聚合详情 / 企业匹配 / 覆盖监控"]
        API["独立路由：api/routes/tax_kb.py"]
        MCP["Agent 网关新增 L0 只读税务工具组（AGENT-01/02）<br/>全文直塞 + 修订置顶 + 脱敏画像 + 确定性算税外包"]
        SVC --> API
        SVC --> MCP
        CALC --> MCP
        PROF --> MCP
    end

    subgraph L4["④ 消费与交互层"]
        UI["Vue 3 沉浸式双栏工作台（frontend/）<br/>左：原文 + 修订横幅 + 划词复制 MCP 上下文<br/>右：三层预解读卡 + 12366 问答 + 算税器入口"]
        AG["外部 Agent（WorkBuddy / Codex / Claude Code）<br/>专业实务问答 + 小白到 CPA 带教（不口算、不越权写盘）"]
    end

    API --> UI
    MCP <--> AG
```

### 仓库净化与运行态边界

- **公开 Git 仓库边界**：本仓库只存放程序代码、SQLite Schema、合成/脱敏测试夹具与少量公开元数据契约；**不把大批量抓取的政策网页全文、`tax_kb.sqlite` 数据包或私有企业问答记录提交进公开 Git 树**。
- **运行态位置**：客户端拉取或导入的只读知识包统一存放于 `runtime/local_state/tax_kb/`，属可删除重下缓存与参考索引，不存放源发票主数据，符合 [AGENTS.md](../AGENTS.md) 对 SQLite 用途的约束。
- **离线容错**：知识包未下载、下载失败或网络离线时，已安装的本地版本继续只读可用；即使没有任何知识包，现有发票、成本、做账与 B8 手工测算功能也不受阻断。

---

## 3. 数据库与索引设计（SQLite 5 张核心表 + FTS5 混合检索）

为避免单表混用权威级别、缺失修订废止关系导致 AI 引用已失效条款、以及无法证明未漏报，数据库在基础三表（原文、预解读、切片）之上扩展为 **5 组核心表 + FTS5 全文虚拟表**（同时保持标准 SQL 语义，后续若迁至 PostgreSQL + `pgvector` 可直接同构映射）：

```sql
-- 1. 公开法规与 12366 业务问答主表
CREATE TABLE tax_kb_documents (
    id INTEGER PRIMARY KEY,
    authority_level TEXT NOT NULL CHECK (
        authority_level IN ('A_STATUTE', 'B_OFFICIAL_QA', 'B_INTERPRETATION')
    ),                                     -- 严格对应 A 级原文 vs B 级官方问答/解读
    source_type TEXT NOT NULL CHECK (
        source_type IN ('REGULATION', 'FAQ', 'INTERPRETATION')
    ),
    doc_no TEXT,                           -- 原始发文字号（不设强 UNIQUE：部分文件/FAQ 无文号或修订沿用）
    doc_no_norm TEXT,                      -- 归一化文号，如 '财政部税务总局公告2026年第10号'，供精确匹配
    content_hash TEXT NOT NULL UNIQUE,     -- 规范化(issuer + title + content_md) SHA256 兜底去重
    title TEXT NOT NULL,
    region_code TEXT NOT NULL DEFAULT '000000', -- 000000=全国，省级按 6 位国标码
    tax_tags_json TEXT NOT NULL DEFAULT '[]',   -- JSON 数组，如 ["增值税","小规模纳税人"]
    issuer TEXT NOT NULL,                  -- 发文机关，如 财政部 国家税务总局 / 12366纳税服务平台
    publish_date TEXT,                     -- YYYY-MM-DD
    effective_from TEXT,                   -- 生效日期（未知留 NULL，禁止臆造）
    effective_to TEXT,                     -- 失效日期（可空）
    effective_status TEXT NOT NULL DEFAULT 'UNKNOWN' CHECK (
        effective_status IN ('VALID', 'PARTIAL', 'INVALID', 'PENDING', 'UNKNOWN')
    ),
    content_md TEXT NOT NULL,              -- 清洗后的完整 Markdown 正文（全文直塞唯一真值源）
    raw_url TEXT NOT NULL,                 -- 官方原文链接（合规必备）
    fetched_at TEXT NOT NULL,              -- 采集时间 ISO8601
    coverage_verified_at TEXT              -- 效力状态核对时间
);

CREATE INDEX idx_tax_kb_docs_doc_no_norm ON tax_kb_documents(doc_no_norm);
CREATE INDEX idx_tax_kb_docs_filter ON tax_kb_documents(authority_level, region_code, effective_status, publish_date DESC);

-- 2. 政策修订 / 废止 / 解读关联图谱（防止全文直塞引用已废止条款，并把 12366 问答挂回 A 级法规）
CREATE TABLE tax_kb_relations (
    id INTEGER PRIMARY KEY,
    from_doc_id INTEGER NOT NULL REFERENCES tax_kb_documents(id) ON DELETE CASCADE,
    to_doc_id INTEGER REFERENCES tax_kb_documents(id) ON DELETE SET NULL,
    to_doc_no_raw TEXT,                    -- 目标尚未入库时保留原文号定位
    relation_type TEXT NOT NULL CHECK (
        relation_type IN ('AMENDS', 'REPEALS_FULL', 'REPEALS_PARTIAL', 'INTERPRETS', 'CITES', 'SUPERSEDES')
    ),
    affected_clauses TEXT,                 -- 受影响条款，如 "第二条、第三条第（一）项"
    note TEXT                              -- 简明变更说明
);

CREATE INDEX idx_tax_kb_rel_from ON tax_kb_relations(from_doc_id);
CREATE INDEX idx_tax_kb_rel_to ON tax_kb_relations(to_doc_id);

-- 3. 结构化三层预解读表（一对一，对齐 AUTO-03 入门/中级/CPA 三层教学，离线秒开）
CREATE TABLE tax_kb_insights (
    doc_id INTEGER PRIMARY KEY REFERENCES tax_kb_documents(id) ON DELETE CASCADE,
    one_sentence TEXT NOT NULL,            -- 入门白话层：一句话核心变化/要点
    applicability_checklist_json TEXT NOT NULL, -- 适用前提、排除条件与资格核验项（非“一定能享”）
    action_steps_json TEXT NOT NULL,       -- 中级实务层：操作步骤与留存备查（每项强制带 clause_ref）
    pitfalls_json TEXT NOT NULL,           -- 避坑提示、时效节点与“但书”例外提醒
    cpa_notes_json TEXT NOT NULL,          -- CPA 溯源层：税会差异线索、关联法规、需咨询主管税局边界
    review_status TEXT NOT NULL DEFAULT 'ai_draft' CHECK (
        review_status IN ('ai_draft', 'human_reviewed', 'stale')
    ),
    model_version TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 4. 切片与检索索引层（跨文档检索 + FTS5 全文索引）
CREATE TABLE tax_kb_chunks (
    id INTEGER PRIMARY KEY,
    doc_id INTEGER NOT NULL REFERENCES tax_kb_documents(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    clause_label TEXT,                     -- 如 "第三条" / "问题与答复"
    chunk_text TEXT NOT NULL,
    embedding BLOB                         -- 可选轻量压缩向量（int8/fp16）；缺失时纯 FTS5+文号检索仍完整可用
);

CREATE INDEX idx_tax_kb_chunks_doc ON tax_kb_chunks(doc_id, chunk_index);

-- SQLite FTS5 全文检索虚拟表（构建期生成，支持标题、归一化文号、税种标签与清洗正文检索）
CREATE VIRTUAL TABLE tax_kb_fts USING fts5(
    title,
    doc_no_norm,
    tax_tags_json,
    content_md,
    content='tax_kb_documents',
    content_rowid='id',
    tokenize='unicode61'
);

-- 5. 采集覆盖声明与规则包桥接表（落实防漏报保障 + 驱动算税 stale 闭环）
CREATE TABLE tax_kb_source_coverage (
    source_id TEXT PRIMARY KEY,            -- 如 chinatax_fgk / mof_tax / chinatax_12366_qa
    source_name TEXT NOT NULL,
    authority_level TEXT NOT NULL,
    region_code TEXT NOT NULL DEFAULT '000000',
    last_success_at TEXT,
    coverage_through TEXT,                 -- 已核验覆盖截止日期 YYYY-MM-DD
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK (status IN ('healthy', 'degraded', 'unreachable'))
);

CREATE TABLE tax_kb_rule_links (
    doc_id INTEGER NOT NULL REFERENCES tax_kb_documents(id) ON DELETE CASCADE,
    rule_id TEXT NOT NULL,                 -- 对应可计算规则包的 rule_id（如 vat-small-threshold-2026）
    clause_ref TEXT,
    PRIMARY KEY (doc_id, rule_id)
);

-- 知识包元信息（随包签发，客户端验包与诊断必查）
CREATE TABLE tax_kb_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL                    -- schema_version / bundle_version / built_at / doc_count / coverage_through
);
```

### 核心数据不变量

1. **A/B 级权威硬隔离**：`authority_level='A_STATUTE'` 才允许关联到 `tax_kb_rule_links` 作为规则包复核依据；`B_OFFICIAL_QA`（12366 问答）与 `B_INTERPRETATION`（官方解读）永远只能作辅助参考、提示与问答语料，绝不自动升级为计税规则；C/D 级自媒体与视频号禁止进入本数据库。
2. **`ai_draft` 永不冒充官方结论**：`tax_kb_insights` 明确记录 `review_status`（`ai_draft / human_reviewed / stale`），并与原文 `tax_kb_documents` 分表隔离；发生修订/废止时旧解读自动标 `stale`。
3. **修订关系强制联动**：文档被后续文件部分或全部废止时，必须写入 `tax_kb_relations` 的 `affected_clauses`，确保客户端展示与 MCP 全文返回时置顶高亮，避免“全文直塞反而误引已废止条款”。

---

## 4. 后端程序逻辑设计

后端拆分为两条完全隔离的流水线：**中心侧知识包构建流水线**（离线/定时产出静态包）与**本机 InvoiceHub 只读检索与上下文服务**。

### 4.1 中心化低频采集与知识包构建流水线（零服务器静态分发）

1. **安全低频与游标防漏报**：
   - 不采用“只抓列表页第 1 页”的脆弱策略（季末/年末税务总局与财政部常单日连发多条公告）；改为按时间倒序翻页，直到连续命中多条已存在的 `content_hash` 或触达单轮安全页数上限才停止，请求间强制随机退避限速（`5~10s`），尊重目标站访问条款。
   - 任何单源抓取失败均如实写入 `tax_kb_source_coverage`（递增 `consecutive_failures`、降级 `status`），**严禁用“无新增”掩盖采集失败**。
2. **清洗与结构化抽取**：
   - 剥离政务网站冗余导航/脚本/样式，转为统一条款编号格式的纯净 Markdown；
   - 归一化发文字号（统一括号 `〔〕`/`[]`/`()`、空格与简称）并写入 `doc_no_norm`；
   - 基于正则+复核规则识别“自……起施行”“……同时废止”“对……第 X 条修改如下”等显式修订关系，写入 `tax_kb_relations` 待核验或确认。
3. **异步 AI 预解读与程序化防幻觉校验**：
   - 调用外部构建阶段模型（开启严格 JSON Schema 输出），按[AUTO-03](AUTOMATION_WORKFLOWS_AND_SPECIALIZATION_DESIGN.md#43-面向财会小白学生与初学者的渐进式成长体系入门--中级实务--cpa-级严谨度)的三层结构生成 `tax_kb_insights`；
   - **Prompt 铁律**：严禁输出“帮您省多少钱”的臆测金额、严禁替具体企业拍板“肯定适用”、严禁输出筹划/节税方案；把“谁能享 + 省多少钱 + 怎么申报”校准为**“核心变化 + 适用前提与排除条件核对项 + 实操与留存要点（强制附 `[依据：第X条]`）+ 避坑/税会差异/时效边界”**；
   - **入库机检门禁**：程序自动校验每条实操与避坑项携带的 `clause_ref` 在 `content_md` 中真实存在，缺失或编造条款号的草稿直接拦截重试或标记跳过，绝不写入脏解读。
4. **打包与客户端安全更新**：
   - 构建完成后运行 `VACUUM` + `FTS5 optimize` 生成只读包 `tax_kb_<version>.sqlite`、`manifest.json`（含版本、覆盖截止日、来源健康摘要、文档计数、增量差异说明）与 `.sha256` 校验文件；
   - InvoiceHub 客户端在设置/工作台提供手动「检查知识包更新」与「导入本地知识包」，下载后先核验 SHA-256 与 `schema_version` 兼容性，再以原子替换挂入 `runtime/local_state/tax_kb/current.sqlite`（只读 `mode=ro` 打开，保留上一版本便于失败回退）。

### 4.2 本机服务层与 Hybrid Search（不扩充 `AppState`）

按[目录规则](architecture/FILE_MAP.md#directory-rules)拆为独立模块（未来拟议路径，当前未创建）：
- `src/invoice_hub/storage/tax_kb.py`：只读 SQLite 连接池、包校验/原子切换、Hybrid Search 与关系查询；
- `src/invoice_hub/services/tax_kb.py`：`TaxKnowledgeService`（列表筛选、聚合详情、公司画像匹配、覆盖声明、MCP 富语义上下文拼装）；
- `src/invoice_hub/api/routes/tax_kb.py`：FastAPI 路由挂载（由 `create_app` 注册，不进 `AppState` 转发门面）。

**混合检索（Hybrid Search）排序策略**：
财税查询极度依赖精确文号与专有税目，不能单靠语义向量：
1. **L1 文号精确/前缀命中**：查询词经归一化后直接命中 `doc_no_norm`（如 `2026年10号`、`财税2016 12号`）给予最高基础分；
2. **L2 FTS5 关键词召回**：使用中文分词/双字切分（或查询词拆分）在 `tax_kb_fts` 上按 BM25 召回标题、标签与正文条款；
3. **L3 语义向量召回（可选增强）**：当知识包包含轻量量化 `embedding` 且本机/外部提供查询向量时参与召回，无向量环境自动平滑降级为 `L1 + L2` 零依赖离线检索；
4. **RRF 融合 + 效力与地域加权**：`VALID > PARTIAL > UNKNOWN > PENDING > INVALID`；默认优先「当前公司所在省级代码 + `000000` 全国」，已废止文件默认折叠且允许按 `as_of_date` 历史属期回查。

### 4.3 本机 HTTP API 草案

| 接口 | 语义与关键约束 |
|---|---|
| `GET /api/v1/tax-kb/status` | 当前已安装知识包版本、构建时间、覆盖截止日、各官方源可达状态与缺包提示 |
| `GET /api/v1/tax-kb/documents` | 支持 `q`、`authority_level`、`source_type`、`region_code`、`tax_tag`、`effective_status`、`include_invalid`、`page/page_size`（上限 100），返回列表摘要与 `one_sentence` |
| `GET /api/v1/tax-kb/documents/{doc_id}` | **聚合详情**：一次返回完整 `content_md`、上游/下游 `relations`（修订/废止置顶清单）、关联 12366 问答列表、`tax_kb_insights` 三层结构化卡片、以及 `linked_rules` |
| `GET /api/v1/tax-kb/companies/{company_id}/matches` | 只读结合公司档案（地区、当前纳税人身份、会计准则、税费种认定）筛选“与本公司相关的近期新政与高频 12366 问答”，每条强制附 `match_reasons`（无法解释原因的条目不推送） |
| `POST /api/v1/tax-kb/bundle/import` | 用户显式选择或拉取新知识包后校验 SHA-256、schema 与完整性并原子切换；校验失败保留旧包 |

---

## 5. Agent MCP 深度关联设计（Mode 1 核心放大器）

本方案与 [AGENT-01](PRODUCT_BACKLOG.md#agent-01) / [AGENT-02](PRODUCT_BACKLOG.md#agent-02) 深度融合：InvoiceHub 不内置大模型，而是通过本地 MCP 网关向 WorkBuddy / Codex / Claude Code 暴露**可溯源、防幻觉、带脱敏企业上下文的税务知识与确定性算税工具集**。

### 5.1 新增 L0 只读税务知识 MCP 工具目录

所有工具均归入 [Agent 接入设计 §4](AGENT_ACCESS_DESIGN.md#4-能力目录与分级) 的 **L0 只读级别**，完整受 §5.4 脱敏与 §5.6 灵活控制模型（谁 × 看哪家公司 × 看什么模块 × 看多细）约束：

| MCP 工具名 | 核心参数 | 返回内容（富语义 + 依据链） | 关键防幻觉约束 |
|---|---|---|---|
| `invoicehub.search_tax_kb` | `query`, `region_code?`, `tax_type?`, `authority_level?`, `as_of_date?`, `include_invalid=false`, `limit<=20` | 混合检索候选列表：含 `doc_id`、`authority_level(A/B)`、`doc_no`、`effective_status`、`one_sentence`、`raw_url`、命中条款摘要、当前知识包 `coverage_through` | 显式返回覆盖截止日与源健康状态，防止 Agent 把“库里没查到”误说成“政策没变” |
| `invoicehub.get_tax_policy_full` | `doc_id`, `include_relations=true`, `include_related_qa=true` | **完整 `content_md` 原文（绝不切片）** + **置顶修订/废止警告清单** + 预解读三层结构 + 关联 12366 问答 + 官方原文 URL | 工具说明强制要求 Agent 先核对 `amendments_and_repeals` 再引用正文条款，避免遗漏“但书”与废止条文 |
| `invoicehub.get_company_tax_profile` | `company_id`, `period?` | 当前公司**脱敏税务画像**：版本化纳税人身份史、地区代码、行业、会计准则、税费种认定、B8 已申报/已缴/手工测算状态、以及（若 `AUTO-04` 已同步）异常凭证/优惠资格提示 | 受 §5.4/§5.6 严格控制：默认脱敏（不返真实公司名、税号、原票明细与私密路径）；未知项一律返回 `null` + `missing_fields`，不补默认值 |
| `invoicehub.explain_tax_estimate` | `company_id`, `month`, `tax_type` | 返回后端确定性算税的 `CalculationTrace`、输入来源、阻断 `blockers` 及关联 `rule_id / doc_id` | 让外部 Agent 基于后端真实算式逐行带教小白，严禁 Agent 自行编造计算过程 |
| `invoicehub.tax_calc_preview`（D0/D1 落地后开放） | 税种 + 十进制字符串参数 + 显式假设声明 | 调用 Python `Decimal` 纯函数引擎返回精确测算结果、`CalculationTrace` 与适用规则版本 | **禁止 LLM 口算税额**：凡涉及具体金额测算，Prompt/Skill 强制指引 Agent 调用此确定性工具 |

### 5.2 四条零幻觉上下文铁律（写入随适配器安装的 InvoiceHub Skill）

当 [AGENT-01](PRODUCT_BACKLOG.md#agent-01) 为 WorkBuddy / Codex / Claude Code 一键安装 InvoiceHub Skill 时，税务知识解答规范固定写入以下四条约束：
1. **单篇全文直塞，跨篇按需检索**：解读某份政策必须先调 `get_tax_policy_full` 读取完整原文与修订关系，禁止仅凭搜索摘要或切片片段下结论；涉及关联旧政/12366 实务口径时再调 `search_tax_kb` 交叉核验。
2. **区分权威级别，严禁混淆法条与问答**：回答中必须显式标注引用来源属于「A 级官方原文（文号 + 条款）」还是「B 级 12366 官方问答（地区 + 日期）」，不能把 B 级问答或 `ai_draft` 预解读冒充法定强制条文。
3. **算钱调 `Decimal` 引擎，不靠大模型心算**：任何价税分离、留抵结转、起征点边界、附加税舍入与所得税预缴金额，必须调用后端确定性接口（当前无已签署规则的税种须如实说明“待复核/手工假设”）。
4. **条件逐项核对，不替用户拍板或做筹划**：回答“我们公司能用吗”时，基于 `get_company_tax_profile` 输出**逐项条件核对表（已满足 / 不满足 / 缺证据待人工确认）**；原文未规定的细节必须明说“当前文件未明确规定，建议咨询 12366 或主管税务机关确认”，绝不编造税率、截止日期或激进节税方案。

### 5.3 与 `AUTO-03` / `AUTO-04` 的端到端联动场景

- **日常涉税问答与小白带教**：用户在 WorkBuddy / Codex / Claude Code 提问业务涉税处理 → Agent 调 `get_company_tax_profile` + `search_tax_kb` + `get_tax_policy_full`（A 级法条 + B 级 12366 问答）+ 确定性算税工具 → 按 `AUTO-03` 入门/中级/CPA 深度给出带条款依据与留存备查清单的解答。
- **电税异常红灯直达知识库**：`AUTO-04` 在电税只读巡检捕获「取得异常凭证」或「优惠资格差异」→ 页面一键定位关联 A 级异常凭证公告与 12366 进项转出问答，并支持一键把脱敏上下文交给外部 Agent 协助梳理进项转出分录与备查材料（最终凭证仍经软件校验与人工确认落盘）。
- **政策变更驱动测算 `stale` 闭环**：当新版本知识包引入某条 A 级法规的 `AMENDS / REPEALS_*` 记录，且命中 `tax_kb_rule_links` 时，系统向用户展示“你关联的规则所依文号已变更”提示，并按[政策来源与核验 §5](TAX_POLICY_SOURCES_AND_REVIEW.md#5-变更流水线与发布纪律)由人工复核签署新版规则包后，把受影响的历史测算标记 `stale`（不覆写已归档记录）。

---

## 6. Vue 3 前端读取与双栏显示设计

新界面严格在 `frontend/`（Vue 3 + TypeScript）开发并提交 `web/static/app/` 构建产物，完整遵守[工作区前端设计标准](design/WORKSPACE_UI_STANDARD.md)（令牌、浅/深色、`?no_skin=1`、390px 窄屏与键盘可达），不另起 React 技术栈。

### 6.1 导航与视图组织

挂接在 [AUTO-01](PRODUCT_BACKLOG.md#auto-01)「自动化」下拉分栏的 **「税务测算与政策知识库」** 下，顶部提供三个清晰子页签：
1. **税费测算与申报记录**：承接现有 B8（`CompanyTax.vue`）及后续 D1–D3 政策测算、申报表映射与征期备查；展开“怎么算的”依据文号时可直接跳转至下方双栏原文页。
2. **政策与 12366 知识库**：主列表检索与沉浸式双栏阅读器。
3. **本公司相关变动与待办**：基于当前公司档案展示命中的新政、修订提示与未核对项（每条标明“为什么与本公司有关”，绝不做噪音资讯流）。

### 6.2 列表检索页

- **顶部三 Tab**：`权威法规原文（A 级）` | `12366 实务问答（B 级）` | `全部（按权威分级标徽）`。
- **高频筛选栏**：地区（默认自动选中「当前公司所在省 + 全国」）、税种标签、效力状态（默认筛选有效/部分有效，可一键勾选包含已废止）、发文时间范围、文号/关键字混合搜索框。
- **覆盖声明状态条（防漏报必显）**：列表顶部固定显示当前知识包版本、覆盖截止日、各官方源同步健康状态与「检查/导入知识包」入口；离线或部分源不可达时明确标黄提示，不静默。
- **列表卡片**：标题、权威等级徽章（`A 级原文` / `B 级 12366`）、效力状态标签、发文字号、发文日期、发文机关；若存在预解读 `one_sentence`，直接在标题下方透出一行灰色摘要，提升扫读效率。

### 6.3 沉浸式双栏详情页（Mode 1：静态三层卡 + 一键交接外部 Agent）

桌面端采用 **65% 左栏 / 35% 右栏（支持折叠）** 双栏阅读，390px 窄屏自动收折为标签切换或底部抽屉：

- **左侧主阅读区（权威原文）**：
  - **修订/废止置顶横幅**：凡 `effective_status` 为 `PARTIAL / INVALID` 或存在下游 `AMENDS / REPEALS_*` 关系，在正文正上方以醒目警示条列出受影响条款与新规直达链接；
  - **元数据头部**：发文字号、发文机关、发文/生效日期、效力标签、右上角常驻「查看官方原文」外链按钮；
  - **正文渲染**：受控 Markdown 渲染（防 XSS，禁用原始 HTML 脚本执行），高亮条款编号（支持右栏 `[依据：第X条]` 点击平滑定位滚动）；
  - **划词交互**：用户选中任意晦涩法条段落时，浮出轻量操作条 **「复制条款与 MCP 提问包」**（以及当已有活跃 MCP 会话时的 **「推送至已配对 Agent 上下文」**），直接携带 `doc_id`、文号、选中原文及当前公司脱敏档案 ID，方便在 WorkBuddy / Codex / Claude Code 中无缝追问。
- **右侧专业解读与关联侧边栏（离线秒开）**：
  - **顶部权威隔离标识**：明确标示当前卡片为 `AI 预解读草稿（仅供参考）` 或 `已人工复核`，与左侧官方原文在视觉上清晰区隔；
  - **四组可折叠结构化卡片（对齐 `AUTO-03` 三层教学）**：
    1. **一句话看懂（入门层）**；
    2. **适用前提与本公司核对项（对照当前公司身份/地区/行业/税费种认定列出已满足与待确认项）**；
    3. **实操要点与留存备查（中级层，每条附可点击跳转左侧正文的 `[依据：第X条]`）**；
    4. **避坑提示、时效边界与税会差异（CPA 深度层）**；
  - **中部关联模块**：展示关联的 **12366 官方实务问答** 折叠列表，以及**确定性算税器直达按钮**（如关联某税种测算，跳转使用 `Decimal` 引擎计算）；
  - **底部 Agent 追问快捷区（Mode 1 无内置模型）**：提供 2~3 个面向当前文档的**快捷提问模板胶囊**（如“结合本公司画像核对是否适用”、“对比关联旧政的核心变化”、“对应分录与申报留存备查清单”），点击一键复制结构化提问并提示调用 `invoicehub.get_tax_policy_full` + `get_company_tax_profile` 交给外部 Agent 深入解答；
  - **常驻合规底栏**：*“AI 预解读与外部 Agent 问答仅供参考，不构成税务裁定、申报依据或筹划建议；具体执行请以税务机关官方原文及主管税务机关口径为准。”*

### 6.4 未来可选扩展位（Phase K4，非首期范围）

后续若用户需要“不离开 InvoiceHub 窗口即可在右侧边栏直接流式追问”，可按 [OCR-01](PRODUCT_BACKLOG.md#ocr-01) 的模式新增**默认关闭的 BYOK（用户自带 OpenAI 兼容 API Key 或本机 Ollama）**直连配置：凭据存系统凭据库、外发云端前显式走 `AGENT-01 §5.4` 脱敏开关、复用同一套「全文直塞 + 修订置顶 + 确定性工具调用」编排逻辑，不破坏 Mode 1 的零内置模型默认架构。

---

## 7. 与既有税务与工程红线的对齐清单

| 既有约束来源 | 本设计守护方式 |
|---|---|
| [TAX_WORKBENCH.md](architecture/rules/TAX_WORKBENCH.md) 来源分级 | 数据库 `authority_level` 硬约束隔离 A 级原文与 B 级 12366 问答；C/D 级永不入库；只有 A 级经人工签署才能进入可计算规则包 |
| [TAX_WORKBENCH.md](architecture/rules/TAX_WORKBENCH.md) 数值与输出边界 | 所有金额计算由 Python `Decimal` 确定性引擎执行，禁止 LLM/MCP 靠文本口算税额；禁止生成税收筹划/节税方案或替用户定夺资格 |
| [TAX_POLICY_SOURCES_AND_REVIEW.md](TAX_POLICY_SOURCES_AND_REVIEW.md) 防漏报与公开树净化 | 游标翻页采集 + `tax_kb_source_coverage` 显式展示覆盖截止日与失败状态；全文包仅存 `runtime/local_state/tax_kb/`，不进公开 Git 树 |
| [AGENT_ACCESS_DESIGN.md](AGENT_ACCESS_DESIGN.md) 不内置模型与最小权限 | Mode 1 零内置 LLM；所有税务知识 MCP 工具均为 L0 只读并遵循 §5.4 脱敏与 §5.6 灵活控制模型；不暴露本机绝对路径 |
| [AGENTS.md](../AGENTS.md) 离线单机边界与目录规范 | Plan A 零服务器/零 PG/零 Redis 依赖，客户端断网可用；新服务与路由独立放 `services/tax_kb.py` 与 `api/routes/tax_kb.py`，前端只在 `frontend/` 开发 |

---

## 8. 分阶段落地路线与验收标准

按 `v1.0.0` 上线后总体优先顺序（`1 → 6 → 3 → 2 → 4 || 5`），拆分为两项产品待办（[TAX-01](PRODUCT_BACKLOG.md#tax-01) 与 [TAX-02](PRODUCT_BACKLOG.md#tax-02)）及四个递进里程碑：

| 阶段 | 对应待办与排期位置 | 核心交付物 | 最小验收与停止条件 |
|---|---|---|---|
| **Phase K1：只读知识包底座 + Vue 双栏阅读** | [TAX-01](PRODUCT_BACKLOG.md#tax-01)（可与 `AGENT-01` 并行或紧随其后，第 4/5 优先衔接） | SQLite 5 表 + FTS5 混合检索（文号+关键词）+ `services/tax_kb.py` / `api/routes/tax_kb.py` + SHA-256 验包切换 + 精选脱敏/官方种子测试包（覆盖 `S1–S13` 高频核心税法与典型 12366 问答）+ Vue 双栏原文/三层静态卡/覆盖声明/划词复制 MCP 上下文 | 合成与种子包单测覆盖文号精确命中、FTS 检索、修订/废止横幅置顶、离线可用、坏包/篡改包拒绝切换不破坏旧包；前端覆盖浅/深色/`?no_skin=1`/390px 与零 XSS |
| **Phase K2：Tax Knowledge MCP 联动** | [TAX-02](PRODUCT_BACKLOG.md#tax-02)（随第 4 优先 `AGENT-01/02` 同步落地） | 新增 4 个 L0 只读 MCP 工具（`search_tax_kb`、`get_tax_policy_full`、`get_company_tax_profile`、`explain_tax_estimate`）与 InvoiceHub Skill 税务防幻觉条款 | 自动化回归验证全文直塞不截断、修订条款置顶输出、§5.4 脱敏无泄漏、§5.6 范围越界返 `SCOPE_DENIED`；在 WorkBuddy / Codex / Claude Code 完成合成企业端到端带教实测 |
| **Phase K3：中心化低频同步与预解读构建线** | [TAX-01](PRODUCT_BACKLOG.md#tax-01) 深化（第 5 优先） | 独立的中心化低频游标采集、Markdown 清洗、修订图谱抽取、受控 JSON 预解读 + `clause_ref` 机检脚本与静态 Release 知识包产出流 | 离线 HTML 合成夹具验证游标防漏报、限速退避、失败写 `degraded/unreachable` 不伪造无更新、幻觉条款引用拦截；按[价值评估 §6](TAX_WORKBENCH_VALUE_AND_READINESS.md#6-开发者重新评估清单)以真实会计一个征期打开率与有效反馈作为继续扩张门禁 |
| **Phase K4：算税规则闭环与可选扩展** | 与 D0–D3、`AUTO-04` 联动（第 5 优先深化） | `tax_kb_rule_links` 变动联动规则待复核与测算 `stale`、`tax_calc_preview` 确定性 MCP 算税工具、`AUTO-04` 异常凭证直达知识库；按需评估可选 BYOK/Ollama 侧边栏与未来方案 B 公共 API | 任何 AI 回答均不得修改申报/账套真值或绕过人工签署规则包；历史归档不被新包覆写 |
