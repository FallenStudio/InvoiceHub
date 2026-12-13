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
        "title": f"{PRODUCT_NAME} v{version} 版本更新要点",
        "subtitle": f"{PRODUCT_DISPLAY_NAME} · 本地优先多公司账前与发票工作台",
        "highlights": [
            {
                "category": "多公司工作区与原生设置中心",
                "items": [
                    "全新 Vue 3 多公司工作区：支持引导式建档或导入已有公司资料夹、自定义目录与 6 类标准业务角色映射、跨公司全局检索（⌘K / Ctrl+K）及长宽表底部常驻横向滚动条。",
                    "统一原生设置中心（4 组 13 项单滚动视图）：集中管理目录与产物、运行与独立监控、公司配置总览、服务器只读来源与离线缓存、OCR 服务与界面偏好。",
                ],
            },
            {
                "category": "原始票面预览与文件级管理",
                "items": [
                    "列表行内侧滑直看 PDF、OFD（内置 Java 21 原生页面树离线渲染）与 XML 原始票面，支持 PDF 批量打印。",
                    "目录支持「文件管理与导入」视图：提供无覆盖拖放导入、安全重命名、跨目录移动归档与走系统原生回收站的两步确认删除（绝不永久删除降级）。",
                ],
            },
            {
                "category": "成本分析 V2、库存核销与四维勾稽",
                "items": [
                    "成本分析 V2 拆分货物与服务双路径，按品类月末加权平均核算毛利，支持 6 类灵活定价规则、同口径合同价偏差百分比提示、价格监控与冻结报价归档导出。",
                    "新增「库存与开票」视图：一表并排购入数量、手填开票预估、销项实票与剩余库存，支持严格一致自动接管与数量差异/卖超弹窗确认标红闭环，且绝不污染实际毛利与凭证结转。",
                    "提供进销存、应付/应收往来、进项抵扣用途确认与跨目录同号检查四维勾稽。",
                ],
            },
            {
                "category": "凭证草稿、按需 OCR 与诊断隐私保护",
                "items": [
                    "结合发票、银行流水与工资社保生成凭证草稿并实时校验借贷平衡，默认导出软件无关的「通用凭证表（标准）」。",
                    "支持按需接入 PaddleOCR 官方 API（须显式隐私确认并按公司授权）或自建服务；导出诊断支持包自动遮盖本机主目录、系统用户名、公司目录名与已识别敏感字段。",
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
        "updated_at": "2026-12-02",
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
                "heading": "2. 零产品遥测与显式联网边界",
                "body": (
                    "软件不内置任何统计分析 SDK、广告追踪或后台静默上传。仅在你使用对应功能时才会发起以下可预期联网请求："
                    "（1）更新检查仅向编译期锁定的公开 HTTPS 版本源读取静态版本元数据（托管平台可能记录常规网络请求 IP 与 User-Agent，但不上传任何发票内容或本地路径），且绝不静默下载或安装；"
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
                    {"name": "openpyxl & Pillow", "version": "3.1.5 / 12.3.0", "license": "MIT / HPND", "role": "工作簿生成读回与图像预处理"},
                    {"name": "watchdog / anyio / click / certifi", "version": "locked", "license": "Apache-2.0 / MIT / BSD-3-Clause / MPL-2.0", "role": "文件监控、并发调度与命令行工具"},
                ],
            },
            {
                "category": "前端工作区、图标字体与 OFD 渲染组件",
                "items": [
                    {"name": "Vue 3 & Vue Router & Pinia", "version": "3.5.45 / 5.4.0 / 4.1.0", "license": "MIT", "role": "多公司工作区与原生设置中心前端"},
                    {"name": "OFDRW & Eclipse Temurin Java 21（精简 JRE）", "version": "2.4.0 / 21", "license": "Apache-2.0 & AGPL-3.0（iText） & GPL-2.0-with-Classpath-exception", "role": "本地离线 OFD 电子发票页面树渲染组件"},
                    {"name": "Lucide Icons", "version": "1.8.0（选定节点）", "license": "ISC / MIT", "role": "内置官网与工作区界面图标"},
                    {"name": "Dela Gothic One", "version": "Vendored Latin Subset", "license": "SIL OFL-1.1", "role": "hi. 品牌标识字体"},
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
