# InvoiceHub 文档导航

**第一次使用？** [下载并安装](../README.md#下载与安装) → [添加公司或选择发票目录](USER_GUIDE.md#start) → [核对第一张票](USER_GUIDE.md#invoices)。只想看看软件长什么样，可以先看[产品截图](../README.md#产品预览)。

## 我想完成一件事

| 现在要做什么 | 从这里开始 |
|---|---|
| 找票、查重或打印原票 | [搜索、勾选、预览与打印](USER_GUIDE.md#invoices) |
| 算成本、对进销存或做出入库单 | [成本、单据与勾稽](USER_GUIDE.md#costs) |
| 核对分录、导出凭证 | [凭证草稿与导出](USER_GUIDE.md#vouchers) |
| 识别扫描件或读取服务器目录 | [设置 OCR](USER_GUIDE.md#ocr) · [连接只读目录](USER_GUIDE.md#sources) |
| 找汇总表，弄清关窗口后是否还在监控 | [文件保存位置](USER_GUIDE.md#files) · [监控与退出](USER_GUIDE.md#monitor) |

## 遇到问题

- **打不开或端口被占用**　按[启动排障](STARTUP_TROUBLESHOOTING.md#先判断失败阶段)判断失败阶段。
- **新票没出现或汇总没更新**　先核对[当前目录](USER_GUIDE.md#directories)，再查[监控状态与日志](MONITORING_AND_LOGGING.md#排障顺序)。
- **界面显示异常**　先试[恢复默认外观](USER_GUIDE.md#appearance)。仍有问题时按[反馈步骤](USER_GUIDE.md#help)提交脱敏信息。

## 想接入 WorkBuddy、Codex 或 Claude Code

**下载的 v1.0.0 没有「Agent 与 MCP」设置。** 使用开发版时，先查[当前版本支持哪些功能](../IMPLEMENTATION_STATUS.md#agent-status)。有该设置即可看[配对与自检](AGENT_ACCESS_DESIGN.md#connect)，有「预制任务」再试[四项只读任务](AGENT_ACCESS_DESIGN.md#presets)。

已配对但没收到结果？查看[连接排障](AGENT_ACCESS_DESIGN.md#client-troubleshooting)和[升级后重连](AGENT_ACCESS_DESIGN.md#client-update)。

## 查进度或参与开发

| 想了解什么 | 首选文档 |
|---|---|
| 哪些已发布，哪些只在开发版 | [实现状态](../IMPLEMENTATION_STATUS.md) · [具体分支与提交](BRANCH_STATUS.md) |
| 新版发版前需要做什么 | [发版计划、升级回退与双平台证据表](release/RELEASE_READINESS.md) |
| 哪些场景还要实测 | [验收清单](MIGRATION_GAP_CHECKLIST.md) · [客户端联调记录](AGENT_ACCESS_DESIGN.md#client-acceptance) |
| 下一步做什么，以前改过什么 | [开发顺序](PRODUCT_BACKLOG.md#next-delivery) · [变更日志](../CHANGELOG.md) |
| 理解系统、找实现或修改代码 | [架构图](DEVELOPMENT_ARCHITECTURE.md#overview) · [按问题查代码和测试](architecture/AGENT_TASK_MAP.md#quick-lookup) · [贡献指南](../CONTRIBUTING.md) |
| 让 Agent 开工、接手或收尾 | [开工步骤](architecture/AGENT_TASK_MAP.md#task-start) · [交接方式](AGENT_HANDOFF.md) · [收尾清单](architecture/AGENT_TASK_MAP.md#task-closeout) |
