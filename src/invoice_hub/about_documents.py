"""Bundled offline user-facing documents for Settings -> About (WS-14).

Kept inside ``src/invoice_hub/`` so every source checkout, temporary test workspace,
Windows portable archive, and macOS/Windows Tauri desktop bundle serves identical
zero-network content without parsing engineering-level ``CHANGELOG.md``.
"""

from __future__ import annotations

from invoice_hub.version import (
    DEVELOPER_NAME,
    DEVELOPER_URL,
    LOCAL_WEBSITE_PATH,
    PRODUCT_DISPLAY_NAME,
    PRODUCT_NAME,
    PRODUCT_VERSION,
    RELEASE_PYTHON_VERSION,
    RELEASE_TAG,
    WEBSITE_URL,
)

SHARE_REVIEW_NOTICE = (
    "包含系统信息和诊断日志。部分路径和已识别的敏感字段会被遮盖；"
    "仍可能保留少量事件或命令片段。分享前请检查内容。"
)


def release_notes_payload(version: str = PRODUCT_VERSION) -> dict:
    return {
        "ok": True,
        "version": version,
        "tag": f"v{version}" if not str(version).startswith("v") else str(version),
        "title": f"{PRODUCT_NAME} 当前构建更新要点",
        "subtitle": f"{PRODUCT_DISPLAY_NAME} · 公开下载版的功能以对应发布说明为准",
        "highlights": [
            {
                "category": "按月核对资料与凭证",
                "items": [
                    "在公司总览查看各月缺少的资料，从发票、银行流水和回单追溯到凭证分录。",
                    "分摊跨月收付款，复核重复流水、科目分歧和红蓝票冲销。结账前核查只列出待处理事项，不操作外部账套。",
                ],
            },
            {
                "category": "库存与开票",
                "items": [
                    "在「库存与开票」对比预估和销项实票，查找数量差异。拆票清单可带入单票草稿。",
                    "核对本地电税资料和回执。正式开票、申报仍由你在对应系统中完成。",
                ],
            },
            {
                "category": "税务知识库与办税日历",
                "items": [
                    "查阅官方法规、12366 问答和办税指南。起始页日历默认允许联网，可在知识库设置中切到本地缓存。",
                    "按公司或全局保存解读笔记。配对的外部助手可按权限查询，笔记与导读提案由你批准后保存。",
                ],
            },
            {
                "category": "工作区与设置",
                "items": [
                    "在可选字的 PDF 和部分 OFD 预览中复制文字。设置支持关键词筛选，可管理只读服务器来源、Agent 与 MCP。",
                    "在「关于与更新」离线查看隐私说明和致谢。导出的诊断支持包仍需在分享前检查。",
                ],
            },
        ],
        "links": {
            "changelog_link_key": "changelog",
            "releases_link_key": "releases",
        },
    }


def privacy_notice_payload() -> dict:
    return {
        "ok": True,
        "title": "InvoiceHub 隐私政策与数据边界说明",
        "updated_at": "2026-12-29",
        "summary": (
            "InvoiceHub 采用本地优先（Local-First）架构：源发票、公司资料夹、可重建汇总表与运行状态"
            "始终保存在你选定的本机目录，不包含任何产品遥测或行为埋点。"
        ),
        "sections": [
            {
                "heading": "1. 本地优先与数据主权",
                "body": (
                    "PDF / OFD / XML 源发票、银行流水、工资社保表、配置及生成的 CSV / XLSX / JSON 产物均仅存储在本机。"
                    "根据项目 NOTICE 声明，你的发票、配置、运行状态与导出报表属于你的业务数据，不会因软件采用 AGPL-3.0-or-later 开源协议而被自动开源或上传。"
                ),
            },
            {
                "heading": "2. 零产品遥测、更新检查与服务器连接",
                "body": (
                    "软件不内置任何统计分析 SDK、广告追踪或后台静默上传。自愿开源支持弹窗中的「陪伴天数」仅依据本机运行态数据库首次启用时间在本地计算（老版本升级时可按最早本地事件时间一次性回填且不覆写），不联网上报且不进入反馈或支持包。插画与收款码随包离线提供。赞赏完全自愿，不解锁功能、不构成商业授权、不提供开票服务。更新与服务器连接遵循以下规则。"
                    "（1）手动检查或启用启动后检查时，仅从指定的公开 HTTPS 版本源读取静态版本元数据（托管平台可能记录常规网络请求 IP 与 User-Agent，但不上传任何发票内容或本地路径），且绝不静默下载或安装；"
                    "（2）SFTP / 共享目录只读来源仅连接你自己配置的目标主机并保持远端零写入。"
                ),
            },
            {
                "heading": "3. 按需 OCR 识别授权",
                "body": (
                    "默认安装包不自动调用云端 OCR。仅当你在「设置 › OCR 识别」主动选择 PaddleOCR 官方 API 或自建服务、"
                    "阅读并勾选隐私确认且逐家公司开启授权后，手动触发识别的图片或扫描件才会发送至你所配置的 OCR 服务端点；Access Token 仅保存在本机私有状态目录。"
                ),
            },
            {
                "heading": "4. 问题反馈与诊断支持包脱敏",
                "body": (
                    "应用内反馈在提交或复制前均完整展示将公开的正文预览，并须勾选公开确认；请勿在反馈中粘贴真实客户名称、税号、发票原件或凭据。"
                    f"导出诊断支持包已自动排除源发票与汇总表，并对用户主目录、系统用户名、公司目录名及常见令牌/联系方式/税号执行遮盖，但仍请遵循提示：{SHARE_REVIEW_NOTICE}"
                ),
            },
            {
                "heading": "5. 税务知识库与办税日历",
                "body": (
                    "默认允许联网查询。打开起始页或知识库时，日历缺少有效缓存可自动向 12366 请求月份和地区代码。"
                    "地区可能取自当前公司。联网时官方站点可能收到关键词、筛选条件、文档编号和 IP，请勿输入私密信息。"
                    "在设置的税务知识库中选择「本地缓存」并保存知识库设置，可关闭该模块的联网查询。清缓存会保留笔记。"
                ),
            },
            {
                "heading": "6. Agent 与 MCP",
                "body": (
                    "配对客户端按授权读取资料，默认选择脱敏视图，仍可能看到日期和金额。客户端可能将结果发送到第三方模型服务。"
                    "在「设置 → Agent 与 MCP」查看活动或吊销配对。吊销会停止后续访问，无法收回已发送的内容。"
                    "移除客户端配置与吊销配对需分别操作。税务笔记与导读提案须另行批准。"
                    "本机审计记录工具、参数字段名、状态和请求标识，不保存工具返回的业务结果。请勿分享凭据和配置备份。"
                ),
            },
            {
                "heading": "7. SFTP 凭据",
                "body": (
                    "通过桌面宿主保存的密码和私钥由 macOS 钥匙串或 Windows 凭据管理器保管。来源设置只保存凭据引用。"
                    "诊断支持包排除这些凭据和 Agent 审计事件载荷。"
                ),
            },
        ],
        "links": {
            "privacy_link_key": "privacy",
        },
    }


def acknowledgements_payload(version: str = PRODUCT_VERSION) -> dict:
    return {
        "ok": True,
        "product_version": version,
        "release_tag": RELEASE_TAG if version == PRODUCT_VERSION else f"v{version}",
        "project_license": "AGPL-3.0-or-later",
        "developer": {
            "name": DEVELOPER_NAME,
            "url": DEVELOPER_URL,
            "website_local": LOCAL_WEBSITE_PATH,
            "website_online": WEBSITE_URL,
        },
        "stack_summary": "Vue 3, FastAPI, Tauri 2, PyMuPDF, OFDRW…",
        "data_sovereignty_notice": (
            "InvoiceHub 基于 GNU Affero General Public License v3.0 or later 发布；"
            "用户发票、配置、运行状态与生成报表不属于源代码贡献，不受 AGPL 传染约束。"
        ),
        "groups": [
            {
                "category": "桌面宿主与系统运行时（Tauri 2 & Rust / Python）",
                "items": [
                    {"name": "CPython / python-build-standalone", "version": RELEASE_PYTHON_VERSION, "license": "PSF-2.0", "role": "嵌入式 Python 运行时"},
                    {"name": "Tauri", "version": "2.11.5", "license": "Apache-2.0 OR MIT", "role": "跨平台桌面窗口、托盘与原生桥接宿主"},
                    {"name": "tauri-plugin-dialog / opener / single-instance / updater", "version": "2.x", "license": "Apache-2.0 OR MIT", "role": "原生目录选择、系统外链、单实例锁与签名校验"},
                    {"name": "objc2 / objc2-foundation", "version": "0.6.4 / 0.3.2", "license": "MIT", "role": "macOS 原生接口"},
                    {"name": "objc2-app-kit", "version": "0.3.2", "license": "Zlib OR Apache-2.0 OR MIT", "role": "macOS 图标与角标"},
                    {"name": "security-framework", "version": "3.7.0", "license": "MIT OR Apache-2.0", "role": "macOS 钥匙串"},
                    {"name": "serde_json / sha2 / hmac / getrandom / png / libc / windows-sys", "version": "locked", "license": "Apache-2.0 OR MIT", "role": "宿主通信鉴权、哈希校验、图标与系统调用绑定"},
                    {"name": "Sparkle（macOS 可选组件）", "version": "2.9.2", "license": "MIT", "role": "macOS 历史独立宿主更新框架"},
                ],
            },
            {
                "category": "Python 业务核心与票面提取",
                "items": [
                    {"name": "FastAPI & Starlette & Uvicorn", "version": "0.141.1 / 1.3.1 / 0.52.1", "license": "MIT / BSD-3-Clause", "role": "本地回环 HTTP API 与 SSE 事件流"},
                    {"name": "Pydantic & pydantic-core", "version": "2.13.4 / 2.46.4", "license": "MIT", "role": "接口契约与配置校验"},
                    {"name": "PyMuPDF", "version": "1.28.0", "license": "AGPL-3.0-or-later", "role": "PDF 发票坐标提取与高清票面渲染"},
                    {"name": "openpyxl & Pillow", "version": "3.1.5 / 12.3.0", "license": "MIT / MIT-CMU", "role": "工作簿生成读回与图像预处理"},
                    {"name": "watchdog / anyio / click / certifi", "version": "locked", "license": "Apache-2.0 / MIT / BSD-3-Clause / MPL-2.0", "role": "文件监控、并发调度与命令行工具"},
                ],
            },
            {
                "category": "前端工作区、图标字体与 OFD 渲染组件",
                "items": [
                    {"name": "Vue 3 & Vue Router & Pinia", "version": "3.5.45 / 5.4.0 / 4.1.0", "license": "MIT", "role": "多公司工作区与原生设置中心前端"},
                    {"name": "OFDRW & Eclipse Temurin Java 21（精简 JRE）", "version": "2.4.0 / 21", "license": "Apache-2.0 & AGPL-3.0（iText） & GPL-2.0-with-Classpath-exception", "role": "本地离线 OFD 电子发票页面树渲染组件"},
                    {"name": "Lucide Icons", "version": "1.8.0（选定节点）", "license": "ISC / MIT", "role": "内置官网与工作区界面图标"},
                    {"name": "Dela Gothic One", "version": "Vendored Latin Subset", "license": "SIL OFL-1.1", "role": "hi. 品牌标识与官网字体"},
                    {"name": "ZCOOL KuaiLe / Nunito / Zen Maru Gothic / Noto Sans SC", "version": "Vendored UI Subsets", "license": "SIL OFL-1.1", "role": "内置装饰皮肤（Ink Pulse / Animal Island）本地字体子集"},
                ],
            },
        ],
        # Public tax/accounting sources and the educational disclaimer are bundled offline here
        # alongside THIRD_PARTY_NOTICES.md so Settings -> About -> Acknowledgements serves them
        # consistently for Tax Workbench, Tax KB, Industry Tax Atlas, and Novice Growth modules.
        "public_data_sources": [
            {
                "name": "国家税务总局税收政策法规库",
                "source": "fgk.chinatax.gov.cn",
                "authority": "A 级法规公文",
                "role": "税务工作台、公开税法知识库与行业财税图谱引用的法律、法规、规章及规范性文件原文",
            },
            {
                "name": "全国 36 省统一税费知识库（免登录公开通道）",
                "source": "znhd.<省>.chinatax.gov.cn:8443",
                "authority": "B 级问答与办税指南",
                "role": "按所选省份实时检索地方税费口径、热点问答与操作说明（出站严禁携带企业名、税号或金额）",
            },
            {
                "name": "12366 纳税服务平台与月度办税日历",
                "source": "12366.chinatax.gov.cn",
                "authority": "B 级服务口径与征期",
                "role": "提供月度申报征期节点参考与高频实务问答，不替代主管税务机关个案答复",
            },
            {
                "name": "财政部 / 中国政府网 / 国家法律法规数据库",
                "source": "mof.gov.cn / www.gov.cn / flk.npc.gov.cn",
                "authority": "A 级法律与会计准则",
                "role": "会计准则对照（小企业会计准则 / 企业会计准则）与涉税基本法律条文溯源",
            },
            {
                "name": "国家税务总局公开操作指引与空白导入模板契约",
                "source": "pt:20260401 / mx;20250501（公开列头规范）",
                "authority": "公开格式契约",
                "role": "数电票蓝字前置规则与官方空白模板就地填充；本软件不附带官方模板二进制副本，需用户自行从电子税务局下载",
            },
        ],
        "learning_disclaimer": {
            "title": "财税学习与辅助自查免责声明",
            "summary": (
                "InvoiceHub 中的税务工作台、税务公开知识库、行业财税图谱、新手三层成长解析与演练沙箱"
                "均以财税学习、知识梳理与内部账前自查辅助为目的，不构成任何执业意见或正式纳税裁定。"
            ),
            "points": [
                "非执业建议声明：上述模块展示的税种、税率档位、会计分录示例、三层导读与外部 Agent 解读笔记均不构成注册会计师（CPA）、税务师或律师的专业鉴证与咨询意见，亦不替代主管税务机关的正式认定或个案答复。",
                "以法定认定与现行原文为准：企业实际应申报税费种、计税方式、适用税率/征收率与阶段性优惠资格，一律以电子税务局有效《税费种认定》及现行有效 A 级法律法规原文为准；阶段性优惠存在到期或地方调整风险，使用前须核验最新原文。",
                "严守合规与人工终态红线：本软件不提供税收筹划、避税方案或无票/虚开建议，亦绝不自动执行正式发票开具、正式纳税申报、更正申报或税款扣缴；一切对外报送与开票决定须由人工最终复核并承担相应责任。",
                "风险自担边界：软件内本地图谱、规则预检与离线缓存内容可能存在时滞、理解偏差或未覆盖特殊行业/地区口径；因直接照搬学习或演示结果导致申报差异、滞纳金或税务风险的，由使用者自行承担责任，开发者与开源贡献者不承担连带法律责任。",
            ],
        },
        "links": {
            "notices_link_key": "notices",
            "github_link_key": "github",
        },
    }
