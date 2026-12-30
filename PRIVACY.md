# 隐私政策与数据边界说明 / Privacy Notice

## 中文说明

2026-12-29 更新。税务知识库与 Agent 条款适用于提供相应入口的开发版和后续版本。已发布的 v1.0.0 不含这两个入口。

InvoiceHub 采用**本地优先（Local-First）**设计处理发票与关联财税资料。除非你主动执行导出、分享或开启显式外部服务，源发票（PDF / OFD / XML）、银行流水、工资社保表、配置文件、可重建的 CSV / XLSX / JSON 汇总投影、独立监控状态及做账底稿始终保存在你本机选定的目录中。

1. **零产品遥测与数据主权**：本软件不包含任何产品统计分析、广告追踪或静默行为埋点。用于开源支持弹窗「陪伴天数」展示的首次启用时间（`app.first_opened_at`）仅在本机运行态数据库只写一次（老版本升级时可按本机运行态数据库最早事件时间一次性回填，且此后不再覆写），仅在本机计算天数，不上传任何外部服务，也不进入反馈或诊断支持包；内置赞赏插画与收款码全部离线随包提供。赞赏完全自愿，不解锁功能、不构成商业授权、不提供开票服务。根据仓库 `NOTICE` 声明，你的源发票、配置、运行状态与生成报表属于你的业务数据，不属于源代码贡献，不会因软件采用 `AGPL-3.0-or-later` 许可而被自动公开或传染。
2. **更新检查与只读远程源**：检查更新仅向编译期固定白名单内的公开 HTTPS 版本源读取静态版本元数据（托管服务可能接触常规网络元数据如请求 IP 与 User-Agent，但绝不上传发票内容或本地文件路径），且更新是否下载安装完全由你决定，绝不静默下载或强制重启安装。挂载共享或 SFTP 服务器来源仅连接你自行配置的目标地址并严格保持远端只读。
3. **按需 OCR 授权边界**：默认桌面包不自动发起云端 OCR 请求。仅当你在「设置 › OCR 识别」主动选择 PaddleOCR 官方 API 或自建服务、勾选云端隐私确认并逐家公司开启授权后，手动提交识别的扫描件或截图才会发往你配置的端点；Access Token 仅保存在本机私有状态目录。
4. **公开反馈与诊断支持包脱敏**：应用内问题报告与功能建议在复制或提交前均展示完整公开预览并须勾选公开确认；GitHub Issues、Pull Requests 与 Releases 受 GitHub 平台隐私政策约束，请勿粘贴真实发票、客户名称、税号或密钥。导出的**诊断支持包**已排除全部源发票与汇总投影文件，并对用户主目录、系统用户名、已登记公司资料夹路径/名称及已识别的令牌、邮箱、手机号、税号与银行账号样式串执行遮盖；但仍可能保留少量事件或命令片段，**对外分享前请自行打开压缩包检查内容**。
5. **SFTP 认证凭据**。通过桌面宿主保存的密码和私钥由 macOS 钥匙串或 Windows 凭据管理器保管。来源设置仅记录凭据引用。验证通过的服务器收到 SSH 认证请求，私钥仅在本机握手期间短暂交给 OpenSSH。诊断支持包排除这些凭据。

### 税务知识库与办税日历

开发版默认允许联网查询。打开起始页或知识库时，办税日历可能自动请求 12366。有效缓存未命中时，请求包含月份和地区代码，地区可能来自当前公司的地区设置。联网检索、翻页、打开原文或探测来源时，税务机关等官方站点可能收到关键词、筛选条件、地区、页码或文档编号，也可看到 IP 等网络信息。请勿将票号、企业名称、税号、金额或其他私密信息填入检索词。

在「设置 → 税务知识库」选择「本地缓存」并保存知识库设置，可停止该模块的联网查询。此设置不影响主动打开外部链接或其他联网功能。政策与问答缓存在本机，清理缓存不会删除单独保存的笔记。常用词保存在当前浏览器。公司画像匹配在本机完成。

### Agent 与 MCP

- 外部客户端需配对，按授权读取指定范围内的发票、金额、成本、凭证状态或税务资料。新配对默认选择脱敏视图，无匹配规则时询问。仅摘要、脱敏视图和完整只读的可见内容不同。脱敏后仍可能包含日期与金额。
- 本机通道只连接本机客户端。客户端可能把工具结果、问题或粘贴的正文发给第三方模型服务。使用前请核对客户端的发送与保存设置。外部服务如何保留和删除信息取决于其政策。
- 在「设置 → Agent 与 MCP」查看活动、限制范围或吊销配对。吊销会中止后续访问，无法收回已发送的内容。移除客户端配置与吊销配对是两个操作。税务笔记和导读提案须另行人工批准才会保存。
- 本机活动记录包括工具名、参数字段名、授权状态、耗时和请求标识，不记录工具返回的业务结果。配置客户端时会在本机私有备份原配置。配对凭据和这些备份不应对外分享。诊断支持包会移除 Agent 审计事件的载荷与标识。

未来任何新增托管或联网功能在启用前均须经过独立隐私审查并显著告知。

---

## English Summary

InvoiceHub is designed to process invoices and accounting materials locally. Source invoices, configuration, generated CSV/XLSX/JSON projections, monitor state, and accounting drafts remain in locations selected by the user unless explicitly exported or shared.

The application contains no product analytics or telemetry. The first-opened timestamp (`app.first_opened_at`) used to display local companion days in the voluntary sponsor modal is written once in the local runtime SQLite database (on upgrades, it may backfill once from the earliest local event timestamp and is never overwritten), computed locally only, never transmitted, and excluded from feedback and diagnostic packages. The illustrations and QR codes ship offline. Voluntary support grants no additional features or commercial license and includes no invoicing service. Explicit update checks only fetch static release metadata from allowlisted HTTPS feeds and never silently download or install updates. Optional OCR API calls require explicit user configuration, cloud-consent acknowledgment, and per-company opt-in. Exported diagnostic support packages exclude source invoices and projections and mask user home paths, OS usernames, registered company folder paths/names, and recognized tokens/PII patterns; however, users should still review the archive contents before sharing externally. Do not attach real invoices, company data, or credentials to public GitHub issues or pull requests.

The desktop host saves SFTP passwords and private keys in macOS Keychain or Windows Credential Manager. Source settings retain a credential reference. OpenSSH receives a private key locally for the duration of authentication. Diagnostic support packages exclude these credentials.

### Tax information and paired clients

These features are available in development builds that expose them. Online tax lookup is enabled by default. The start page or tax library may request a calendar from 12366 using the month and region when no fresh cache entry exists. Official sites may receive search terms, filters, document IDs and network metadata. Keep business details out of searches. Select local cache in the tax library settings and save to disable its online lookups. Clearing the cache leaves notes intact.

Paired MCP clients can read permitted data, including dates and amounts even in redacted views. Clients may transmit results to external model providers under their own policies. Review access and activity in Agent and MCP settings. Revoking pairing stops future access but cannot recall data already sent. Removing client configuration is separate. Saving proposed tax notes or insights requires separate approval. Local activity records contain request metadata and exclude business results. Do not share credentials or configuration backups.
