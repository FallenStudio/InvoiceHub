# 隐私政策与数据边界说明 / Privacy Notice

## 中文说明

InvoiceHub 采用**本地优先（Local-First）**设计处理发票与关联财税资料。除非你主动执行导出、分享或开启显式外部服务，源发票（PDF / OFD / XML）、银行流水、工资社保表、配置文件、可重建的 CSV / XLSX / JSON 汇总投影、独立监控状态及做账底稿始终保存在你本机选定的目录中。

1. **零产品遥测与数据主权**：本软件不包含任何产品统计分析、广告追踪或静默行为埋点。根据仓库 `NOTICE` 声明，你的源发票、配置、运行状态与生成报表属于你的业务数据，不属于源代码贡献，不会因软件采用 `AGPL-3.0-or-later` 许可而被自动公开或传染。
2. **更新检查与只读远程源**：检查更新仅向编译期固定白名单内的公开 HTTPS 版本源读取静态版本元数据（托管服务可能接触常规网络元数据如请求 IP 与 User-Agent，但绝不上传发票内容或本地文件路径），且更新是否下载安装完全由你决定，绝不静默下载或强制重启安装。挂载共享或 SFTP 服务器来源仅连接你自行配置的目标地址并严格保持远端只读。
3. **按需 OCR 授权边界**：默认桌面包不自动发起云端 OCR 请求。仅当你在「设置 › OCR 识别」主动选择 PaddleOCR 官方 API 或自建服务、勾选云端隐私确认并逐家公司开启授权后，手动提交识别的扫描件或截图才会发往你配置的端点；Access Token 仅保存在本机私有状态目录。
4. **公开反馈与诊断支持包脱敏**：应用内问题报告与功能建议在复制或提交前均展示完整公开预览并须勾选公开确认；GitHub Issues、Pull Requests 与 Releases 受 GitHub 平台隐私政策约束，请勿粘贴真实发票、客户名称、税号或密钥。导出的**诊断支持包**已排除全部源发票与汇总投影文件，并对用户主目录、系统用户名、已登记公司资料夹路径/名称及已识别的令牌、邮箱、手机号、税号与银行账号样式串执行遮盖；但仍可能保留少量事件或命令片段，**对外分享前请自行打开压缩包检查内容**。
5. **SFTP 认证凭据**。通过桌面宿主保存的密码和私钥由 macOS 钥匙串或 Windows 凭据管理器保管。来源设置仅记录凭据引用。验证通过的服务器收到 SSH 认证请求，私钥仅在本机握手期间短暂交给 OpenSSH。诊断支持包排除这些凭据。

未来任何新增托管或联网功能在启用前均须经过独立隐私审查并显著告知。

---

## English Summary

InvoiceHub is designed to process invoices and accounting materials locally. Source invoices, configuration, generated CSV/XLSX/JSON projections, monitor state, and accounting drafts remain in locations selected by the user unless explicitly exported or shared.

The application contains no product analytics or telemetry. Explicit update checks only fetch static release metadata from allowlisted HTTPS feeds and never silently download or install updates. Optional OCR API calls require explicit user configuration, cloud-consent acknowledgment, and per-company opt-in. Exported diagnostic support packages exclude source invoices and projections and mask user home paths, OS usernames, registered company folder paths/names, and recognized tokens/PII patterns; however, users should still review the archive contents before sharing externally. Do not attach real invoices, company data, or credentials to public GitHub issues or pull requests.

The desktop host saves SFTP passwords and private keys in macOS Keychain or Windows Credential Manager. Source settings retain a credential reference. OpenSSH receives a private key locally for the duration of authentication. Diagnostic support packages exclude these credentials.
